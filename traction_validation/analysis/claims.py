"""Traction claim identification and evidence classification (deterministic rules engine).

Per slide:  units (clauses, KPI tiles, table cells, chart series, name lists, logo slides)
            → context filters (team / market / forecast)
            → metric detection → value, period, counterparties
            → classification into one of 14 categories and an evidence level (0–5) with guardrails.

Guardrails are applied here and again to anything Claude proposes (`lexical_level_cap`):
a logo is never a paying customer, pipeline is never revenue, an LOI is never a contract,
an unpaid (or payment-undisclosed) pilot is never a paying customer, bookings are never
recognized revenue, cumulative users are never active customers, forecasts are never traction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from traction_validation.analysis import lexicon as lx
from traction_validation.analysis.numbers import (CUMULATIVE_RE, Money, Number, find_count, find_money, find_multiples,
                                                  find_percents, find_period, fmt_count, fmt_money, years_in)
from traction_validation.analysis.profile import BusinessModel
from traction_validation.extractors.base import DeckDocument, Slide
from traction_validation.models.schemas import (CATEGORY_LABELS, LEVEL_NAMES, NOT_DISCLOSED, ClaimCategory, Confidence,
                                                EvidenceItem, ForecastItem, SeriesPoint, SourceRef, SupportingMetric,
                                                TimeSeries, TractionClaim)
from traction_validation.utils.text import clean_text, excerpt_of, normalize_for_match, split_clauses

C = ClaimCategory
R = lx.RULES_BY_KEY
REVENUE_METRICS = {"arr", "mrr", "revenue"}
COUNT_REQUIRED = {"customers", "active_users", "waitlist", "downloads", "users", "working_with"}
RELATIONAL_METRICS = {"working_with", "logos", "pilots", "paid_pilots", "lois", "partnerships", "pipeline", "qualified_pipeline",
                      "paying_customers", "contracts", "purchase_orders"}
CLINICAL_RE = re.compile(r"\bclinical\s+(?:trials?|studies|study)|\bphase\s+(?:[1-3]|i{1,3})\b|\brandomi[sz]ed\b|\bIRB\b|\bpreclinical\b", re.I)
RELATIONSHIP_VERB_RE = re.compile(r"\b(?:serv(?:e|es|ed|ing)|with|signed|onboarded|live|deployed|used\s+by|in\s+use|trusted|includ\w*|across|at|launched"
                                  r"|running|completed|ongoing|active|won|secured|closed|added|acquired|contracted|partnered|selected|chose|buy|bought|pay)\b", re.I)
REVENUE_ASSERTION_RE = re.compile(r"\b(?:generating|generated?|revenue[- ]generating|revenue[- ]positive|early\s+revenue|first\s+revenue|profitable"
                                  r"|cash[- ]flow\s+positive|grew|grown|growing|growth|increase\w*|doubled|tripled)\b", re.I)
PRE_REVENUE_RE = re.compile(r"\bpre-?revenue\b", re.I)
REVENUE_DESCRIPTOR_RE = re.compile(r"\b(?:model|streams?|strategy|opportunity|potential|mix|share|split|drivers?|sources?|represents?|statements?)\b", re.I)
INTEREST_RE = re.compile(r"\b(?:interest|demand|feedback|excitement|inbound|traction|momentum|enthusiasm|requests?)\b", re.I)
BINDING_RE = re.compile(r"(?<!non-)(?<!non\s)\bbinding\b|\bcontracts?\b|\bcommitted\b|\bcustomers?\b|\borders?\b|\brevenue\b|\bdeals?\b", re.I)
USAGE_VERB_RE = re.compile(r"\b(?:deployed|live|used\s+by|in\s+use|installed|running\s+(?:at|in))\b", re.I)
USAGE_VALUE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(minutes?|mins?|hours?|sessions?|times|days?|messages|visits)\b", re.I)
SHIPPED_RE = re.compile(r"\b(?:shipped|delivered|deployed|installed)\b", re.I)
SOLD_RE = re.compile(r"\bsold\b|\bpurchased\b|\bsales\b", re.I)
PREORDER_RE = re.compile(r"\bpre-?orders?\b|\breservations?\b", re.I)
DEPOSIT_RE = re.compile(r"\bdeposits?\b|\bpaid\s+pre-?orders?\b", re.I)
ORDERS_RE = re.compile(r"\borders?\b", re.I)
ENTITY_COUNT_NOUNS = rf"(?:[\w-]+\s+){{0,2}}(?:{lx.ENTITY_NOUNS})"
NAME_TRIGGER_RE = re.compile(r"(?:\binclud(?:e|es|ing)\b|\bsuch\s+as\b|\blike\b|\bwith\b|\bat\b|\bfrom\b|\bby\b|:)\s+(?P<tail>.+)$", re.I)
NAME_TOKEN_RE = re.compile(r"^(?:[A-Z0-9][\w&.'’+-]*)(?:\s+(?:of|de|la|and|&|the|for)?\s*[A-Z0-9&][\w&.'’+-]*){0,4}$")
NAME_STOPWORDS = {"we", "our", "the", "customers", "clients", "partners", "pilots", "lois", "revenue", "arr", "mrr", "fortune", "leading",
                  "top", "major", "multiple", "several", "others", "more", "many", "various", "us", "usa", "u.s.", "north america",
                  "europe", "q1", "q2", "q3", "q4", "inc", "llc", "ltd", "enterprise", "enterprises", "saas", "b2b", "b2c", "ai",
                  "confidential", "series a", "seed"}
_BARE_FIGURE = re.compile(r"^(?:~|>|<|over\s+|up\s+to\s+)?[$€£]?\s?\d[\d,.]*\s?(?:k|m|mm|b|bn|million|billion)?\+?\s?(?:%|x)?$", re.I)
_LIST_TITLE_RULES = [(re.compile(r"\bLOIs?\b|letters?\s+of\s+intent|\bMOUs?\b", re.I), "lois"),
                     (re.compile(r"\bpilots?\b|\bPOCs?\b|\btrials?\b|design\s+partners", re.I), "pilots"),
                     (re.compile(r"\bpartners?(?:hips?)?\b", re.I), "partnerships"),
                     (re.compile(r"\b(?:customers?|clients?|trusted\s+by|logos|who\s+uses|used\s+by)\b", re.I), "logos"),
                     (re.compile(r"\bpipeline\b|\bprospects?\b", re.I), "pipeline")]


@dataclass
class Unit:
    text: str
    slide: Slide
    in_notes: bool = False
    origin: str = "statement"      # statement | kpi | table | chart | name_list | image_slide
    names: list[str] = field(default_factory=list)


@dataclass
class Classification:
    category: ClaimCategory
    level: int
    paying: str
    basis: str
    misleading: bool = False
    note: str | None = None
    assumptions: list[str] = field(default_factory=list)


@dataclass
class ClaimExtraction:
    claims: list[TractionClaim] = field(default_factory=list)
    supporting: list[SupportingMetric] = field(default_factory=list)
    forecasts: list[ForecastItem] = field(default_factory=list)
    testimonials: list[SourceRef] = field(default_factory=list)
    time_series: list[TimeSeries] = field(default_factory=list)
    logo_slides: list[int] = field(default_factory=list)
    pre_revenue_slides: list[int] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------------------------------------

def _is_label(text: str) -> bool:
    words = text.split()
    return 1 <= len(words) <= 6 and len(text) <= 50 and not re.search(r"\d", text) and not text.endswith((".", "!", "?"))


def _kpi_merge(statements: list[str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(statements):
        current = statements[i]
        nxt = statements[i + 1] if i + 1 < len(statements) else None
        if nxt is not None and _BARE_FIGURE.match(current) and _is_label(nxt):
            out.append((f"{current} {nxt}", "kpi"))
            i += 2
            continue
        if nxt is not None and _is_label(current) and _BARE_FIGURE.match(nxt):
            out.append((f"{nxt} {current}", "kpi"))
            i += 2
            continue
        out.append((current, "statement"))
        i += 1
    return out


_PERIOD_WORDS = r"forecast|projected|projections?|estimated?|est\.?|budget(?:ed)?|plan|target|actuals?"
_HEADER_PERIOD_RE = re.compile(rf"(?:FY\s?)?(?:19|20)\d{{2}}(?:\s?[EFP](?![A-Za-z])|\s+(?:{_PERIOD_WORDS})(?![A-Za-z]))?", re.I)
_FORECAST_CELL_RE = re.compile(r"\b(?:forecast|projected|projection|estimated?|budget(?:ed)?|target|plan)\b", re.I)
_PLACEHOLDER_RE = re.compile(r"\s*\b(?:not\s+(?:forecast|disclosed|available|applicable|reported)|n/a|tbd)(?![\w/]).*$", re.I)


def _period_label(cell: str) -> tuple[str, bool] | None:
    """A table/chart column header that denotes a period: 2025, FY24, Q3 2026, 2027E, 2027 forecast."""
    text = cell.strip()
    match = re.fullmatch(r"(?:FY\s?)?'?((?:19|20)?\d{2})\s?([EFP])?|(Q[1-4]|H[12])\s?'?((?:19|20)?\d{2})\s?([EFP])?", text, re.I)
    if match:
        return text, bool(match.group(2) or match.group(5))
    match = re.fullmatch(rf"(?:FY\s?)?(?:19|20)\d{{2}}\s+({_PERIOD_WORDS})", text, re.I)
    if match:
        return text, not match.group(1).lower().startswith("actual")
    return None


def _flattened_tables(statements: list[str]) -> tuple[list[list[list[str]]], set[int]]:
    """Rebuild tables that PDF extraction flattened into lines (tables without ruling lines).

    A header line of period labels ("Measure 2025 2026 2027 forecast 2028 forecast") followed by lines that start with a
    row label and carry money values ("ARR $210,000 (Nov 30)", "$640,000 (Nov 30)", ...) is read back into rows, so each
    value keeps its column's period and forecast columns stay forecasts. Returns (tables, indexes of consumed statements).
    """
    tables: list[list[list[str]]] = []
    consumed: set[int] = set()
    i = 0
    while i < len(statements):
        header = statements[i]
        periods = list(_HEADER_PERIOD_RE.finditer(header))
        if len(periods) < 2 or find_money(header) or _HEADER_PERIOD_RE.sub("", header[periods[0].start():]).strip(" |,"):
            i += 1
            continue
        label = header[:periods[0].start()].strip(" :|-")
        if len(label.split()) > 4:
            i += 1
            continue
        columns = len(periods)
        rows: list[list] = []
        current: list | None = None
        j = i + 1
        while j < len(statements):
            line = statements[j]
            money = find_money(line)
            if not money:
                break
            lead = line[:money[0].start].strip(" :|-,")
            if lead and re.search(r"[A-Za-z]", lead) and len(lead) <= 40:
                current = [lead, []]
                rows.append(current)
            elif current is None or len(current[1]) >= columns:
                break
            for k, amount in enumerate(money):
                end = money[k + 1].start if k + 1 < len(money) else len(line)
                current[1].append(_PLACEHOLDER_RE.sub("", line[amount.start:end]).strip())
            j += 1
        if rows and any(len(r[1]) >= 2 for r in rows):
            grid = [[label or "Metric", *[p.group(0).strip() for p in periods]]]
            grid += [[name, *(values[:columns] + [""] * (columns - len(values)))] for name, values in rows]
            tables.append(grid)
            consumed.update(range(i, j))
            i = j
        else:
            i += 1
    return tables, consumed


def _year_of(label: str) -> int | None:
    found = re.search(r"((?:19|20)\d{2})|'?(\d{2})(?!\d)", label)
    if not found:
        return None
    return int(found.group(1)) if found.group(1) else 2000 + int(found.group(2))


def _series_value(cell: str) -> float | None:
    money = find_money(cell)
    if money:
        return money[0].value
    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", cell)
    return float(match.group(0).replace(",", "")) if match else None


def _table_units(table: list[list[str]], slide: Slide, today: date, extraction: ClaimExtraction) -> list[Unit]:
    rows = [r for r in table if any(c.strip() for c in r)]
    if len(rows) < 2:
        return []
    header = rows[0]
    periods = [_period_label(c) for c in header[1:]]
    units: list[Unit] = []
    if sum(1 for p in periods if p) >= 2:                       # time-series table: label | 2024 | 2025 | 2026E
        for row in rows[1:]:
            label = row[0]
            points = []
            for cell, period in zip(row[1:], periods):
                if not period or not cell.strip():
                    continue
                year = _year_of(period[0])
                forecast = period[1] or (year is not None and year > today.year) or bool(_FORECAST_CELL_RE.search(cell))
                value = _series_value(cell)
                if value is not None:
                    points.append(SeriesPoint(period=period[0], value=value, is_forecast=forecast, display=cell.strip()))
                text = f"{label} {period[0]}: {cell.strip()}"
                if not forecast:
                    units.append(Unit(text=text, slide=slide, origin="table"))
                else:
                    extraction.forecasts.append(ForecastItem(slide=slide.number, excerpt=excerpt_of(text), metric=_metric_key_of(label),
                                                             value_text=cell.strip()))
            if len(points) >= 2:
                extraction.time_series.append(TimeSeries(label=label, slide=slide.number, points=points,
                                                         labeled_forecast=any(p[1] for p in periods if p)))
        return units
    if len(rows) == 2 and len(header) >= 2:                      # KPI table: header labels / values
        return [Unit(text=f"{v.strip()} {h.strip()}" if _BARE_FIGURE.match(v.strip()) else f"{h.strip()}: {v.strip()}",
                     slide=slide, origin="table") for h, v in zip(header, rows[1]) if h.strip() and v.strip()]
    return [Unit(text=" | ".join(c for c in row if c.strip()), slide=slide, origin="table") for row in rows]


def _metric_key_of(label: str) -> str | None:
    return next((k for k, _ in _detect_metrics(label) if R[k].demand_claim), None)


def _chart_units(statement: str, slide: Slide, today: date, extraction: ClaimExtraction) -> bool:
    """python-pptx chart statements look like 'Title - Series | 2023: 100, 2024: 400'. Returns True if handled."""
    if " | " not in statement:
        return False
    label, _, pairs_text = statement.partition(" | ")
    pairs = re.findall(r"([^,:]+):\s*(-?\d[\d.,]*)", pairs_text)
    if len(pairs) < 2:
        return False
    periods = [(_period_label(cat.strip()), float(val.replace(",", ""))) for cat, val in pairs]
    if sum(1 for p, _ in periods if p) < 2:
        return False
    scale = 1e3 if re.search(r"\(\s?\$?\s?(?:K|000s?)\s?\)", label, re.I) else 1e6 if re.search(r"\(\s?\$?\s?(?:M|MM|millions?)\s?\)", label, re.I) else 1.0
    points = []
    for period, value in periods:
        if not period:
            continue
        year = _year_of(period[0])
        points.append(SeriesPoint(period=period[0], value=value * scale, is_forecast=period[1] or (year is not None and year > today.year),
                                  display=f"{value:g}"))
    extraction.time_series.append(TimeSeries(label=label.strip(), slide=slide.number, points=points,
                                             labeled_forecast=any(p.is_forecast and p.period[-1:].upper() in "EFP" for p in points)
                                             or bool(lx.FORECAST_RE.search(label))))
    return True


def _looks_like_name(text: str) -> bool:
    text = text.strip(" .;:()[]")
    if not text or len(text) > 40 or re.search(r"\d{3,}|%|\$", text):
        return False
    if text.lower() in NAME_STOPWORDS:
        return False
    return bool(NAME_TOKEN_RE.match(text))


def extract_names(text: str) -> list[str]:
    match = NAME_TRIGGER_RE.search(text)
    if not match:
        return []
    tail = re.split(r"\s+(?:to|for|in\s+(?:the|a)|across|who|which|that|where|while|since|through|generating|worth|covering|representing)\s+|,\s+(?:all|each|both)\s+",
                    match.group("tail"))[0]
    tail = re.sub(r"\([^)]*\)", "", tail)
    parts = re.split(r",|;|\s+and\s+|/|\|", tail)
    names = [p.strip(" .;:") for p in parts]
    names = [n for n in names if _looks_like_name(n)]
    return list(dict.fromkeys(names))[:25]


def _slide_units(slide: Slide, today: date, extraction: ClaimExtraction) -> list[Unit]:
    units: list[Unit] = []
    table_rows: set[str] = set()
    table_tokens: set[str] = set()
    flattened, consumed = ([], set()) if slide.tables else _flattened_tables(slide.statements)
    for table in flattened:
        units.extend(_table_units(table, slide, today, extraction))
    statements = [s for k, s in enumerate(slide.statements) if k not in consumed]
    for table in slide.tables:
        units.extend(_table_units(table, slide, today, extraction))
        for row in table:
            table_rows.add(normalize_for_match(" | ".join(c for c in row if c.strip())))
            table_tokens.update(normalize_for_match(" ".join(row)).split())

    # Name-list slides ("Our Customers" followed by names) and logo slides.
    list_metric = next((metric for pattern, metric in _LIST_TITLE_RULES if pattern.search(slide.title or "")), None)
    if list_metric and not lx.SKIP_TITLE_RE.search(slide.title):
        names = [s for s in statements if _looks_like_name(s)]
        if len(names) >= 2 and len(names) >= 0.5 * len(statements):
            units.append(Unit(text=f"{slide.title}: {', '.join(names)}", slide=slide, origin="name_list", names=names))
        elif (slide.image_only or (slide.image_count >= 3 and slide.char_count < 160)) and list_metric in {"logos", "partnerships", "pilots"}:
            units.append(Unit(text=slide.title, slide=slide, origin="image_slide"))

    for statement, origin in _kpi_merge(statements):
        norm = normalize_for_match(statement)
        if norm in table_rows:
            continue
        if table_tokens and re.search(r"\d", statement):
            tokens = norm.split()
            if tokens and sum(t in table_tokens for t in tokens) / len(tokens) >= 0.7:
                continue
        if _chart_units(statement, slide, today, extraction):
            continue
        for clause in split_clauses(statement):
            units.append(Unit(text=clause, slide=slide, origin=origin))
    for note in slide.notes:
        for clause in split_clauses(note):
            units.append(Unit(text=clause, slide=slide, in_notes=True))
    return units


# ---------------------------------------------------------------------------------------------------------
# Context filters
# ---------------------------------------------------------------------------------------------------------

def _has_figure(text: str) -> bool:
    return bool(find_money(text) or re.search(r"\d", text))


def _detect_metrics(text: str) -> list[tuple[str, re.Match[str]]]:
    found = []
    for rule in lx.RULES:
        match = rule.pattern.search(text)
        if match:
            found.append((rule.key, match))
    return found


def forecast_split(text: str, title: str, today: date) -> tuple[str | None, str | None]:
    """Split a clause into (current claim text, forward-looking text). Either may be None."""
    marker = lx.FORECAST_RE.search(text)
    years = years_in(text)
    future = [y for y, est in years if y > today.year or (est and y >= today.year)]
    past = [y for y, est in years if y <= today.year and not est]
    achieved = lx.ACHIEVEMENT_RE.search(text)
    if marker:
        head = text[: marker.start()].strip(" ,;-–(")
        head_metrics = [k for k, _ in _detect_metrics(head) if R[k].demand_claim]
        if head_metrics and _has_figure(head):
            return head, text[marker.start():]
        if achieved and not future:
            return text, None
        if achieved and achieved.start() > marker.start():
            return text, None
        return None, text
    if future and not past and not achieved:
        return None, text
    if lx.FORECAST_TITLE_RE.search(title or "") and not achieved and not past:
        return None, text
    # A slide titled only with future dates ("Milestones: $1.4M ARR in 2027, Series A in 2028") is a plan.
    title_years = years_in(title or "")
    if title_years and all(y > today.year or (est and y >= today.year) for y, est in title_years) and not achieved and not past:
        return None, text
    return text, None


def _relationship_signal(text: str, revenue_words: bool = True) -> bool:
    """Commercial-relationship wording. With revenue_words=False, bare metric names (ARR, revenue) do not count:
    market sizing is routinely written in revenue terms ("SOM: $19M ARR")."""
    if revenue_words and lx.PAYMENT_RE.search(text):
        return True
    if not revenue_words and re.search(r"\b(?:paying|paid|invoiced|billed|sold|purchased|renew\w*)\b", text, re.I) \
            and not R["paid_pilots"].pattern.search(text):
        return True
    return any(R[k].pattern.search(text) for k in ("paid_pilots", "contracts", "lois", "pilots", "paying_customers", "logos", "purchase_orders"))


def is_context_only(text: str, title: str) -> bool:
    """Market sizing, problem statements and competitor facts are not the company's traction."""
    first_person = lx.FIRST_PERSON_RE.search(text)
    if first_person:
        return False
    market_title = bool(lx.MARKET_SIZING_RE.search(title or "") or re.search(r"(?<!to-)(?<!to\s)\bmarkets?\b", title or "", re.I))
    sizing = bool(lx.MARKET_SIZING_RE.search(text)) or (market_title and not lx.TRACTION_TITLE_RE.search(title or ""))
    if sizing and not _relationship_signal(text, revenue_words=False):
        return True  # "SOM: $19M ARR" on a market slide is a market estimate, not the company's ARR
    if lx.MARKET_RE.search(text) and not _relationship_signal(text):
        return True
    if lx.MARKET_TITLE_RE.search(title or "") and not lx.TRACTION_TITLE_RE.search(title or "") and not _relationship_signal(text):
        return True
    return False


# ---------------------------------------------------------------------------------------------------------
# Value, period, basis
# ---------------------------------------------------------------------------------------------------------

def _nearest(candidates: list, anchor: re.Match[str]):
    if not candidates:
        return None
    return min(candidates, key=lambda c: min(abs(c.start - anchor.end()), abs(anchor.start() - c.end)))


def _value_for(metric: str, text: str, anchor: re.Match[str]) -> tuple[str | None, float | None, str | None, float | None, float | None, bool]:
    """(value_text, value, unit, money_value, count_value, currency_assumed)."""
    rule = R[metric]
    money = find_money(text)
    count = find_count(text, rule.count_nouns) if rule.count_nouns else None
    if count is None and metric in {"working_with", "logos"}:
        count = find_count(text, ENTITY_COUNT_NOUNS)
    money_pick: Money | None = _nearest(money, anchor)
    money_value = money_pick.value if money_pick else None
    count_value = count.value if count else None
    if metric in {"revenue_retention", "churn", "repeat", "expansion", "concentration", "conversion_rate"}:
        pct = _nearest(find_percents(text), anchor)
        if pct:
            return pct.text.replace(" ", ""), pct.value, "percent", money_value, count_value, False
    if metric == "growth":
        pct = _nearest(find_percents(text), anchor)
        mult = _nearest(find_multiples(text), anchor)
        if pct:
            return pct.text.replace(" ", ""), pct.value, "percent", money_value, count_value, False
        if mult:
            return mult.text.replace(" ", ""), mult.value, "multiple", money_value, count_value, False
    if metric == "usage":
        pct = _nearest(find_percents(text), anchor)
        if pct:
            return pct.text.replace(" ", ""), pct.value, "percent", money_value, count_value, False
        amount = USAGE_VALUE_RE.search(text)
        if amount:
            return amount.group(0), float(amount.group(1).replace(",", "")), None, money_value, count_value, False
    if metric == "sales_cycle":
        days = re.search(r"(\d+(?:\.\d+)?)\s*(days?|weeks?|months?)", text, re.I)
        if days:
            factor = {"d": 1, "w": 7, "m": 30}[days.group(2)[0].lower()]
            return days.group(0), float(days.group(1)) * factor, "days", money_value, count_value, False
    if rule.money or (money_pick and metric in {"paid_pilots", "purchase_orders", "contracts", "lois", "pipeline", "qualified_pipeline",
                                                  "partnerships", "pricing", "cac", "ltv", "grants_awards"}):
        if money_pick:
            return fmt_money(money_pick.value), money_pick.value, "usd", money_value, count_value, money_pick.currency_assumed
    if count:
        return fmt_count(count.value), count.value, "count", money_value, count_value, False
    if money_pick and metric in {"units_sold", "paying_customers"}:  # a dollar figure is never a customer count
        return fmt_money(money_pick.value), money_pick.value, "usd", money_value, count_value, money_pick.currency_assumed
    return None, None, None, money_value, count_value, False


def _slide_period(slide: Slide) -> tuple[str | None, str]:
    for text in [slide.title, *slide.statements]:
        match = re.search(r"\bas (?:of|at) [^,;.|]{3,30}", text or "", re.I)
        if match:
            period, basis = find_period(match.group(0))
            if period:
                return period, basis
    return None, "not_disclosed"


def _period_for(metric: str, text: str, slide: Slide) -> tuple[str, str, list[str]]:
    assumptions: list[str] = []
    period, basis = find_period(text)
    if CUMULATIVE_RE.search(text) and metric not in {"arr", "mrr"}:
        basis = "cumulative"
        period = period if period and not re.fullmatch(r"(?i)total", period) else "cumulative / to date"
    if not period:
        slide_period, slide_basis = _slide_period(slide)
        if slide_period:
            period, basis = f"{slide_period} (slide-level)", slide_basis
            assumptions.append(f"Period taken from a slide-level date on slide {slide.number}.")
    if metric in {"arr", "mrr"} and basis != "cumulative":
        basis = "run_rate"
    return period or NOT_DISCLOSED, basis, assumptions


def _revenue_basis(text: str, slide: Slide, model: BusinessModel) -> tuple[str, str | None]:
    if lx.RECURRING_RE.search(text):
        return "recurring", None
    if lx.TRANSACTIONAL_RE.search(text):
        return "one_time", None
    slide_text = " ".join([slide.title, *slide.statements])
    if lx.RECURRING_RE.search(slide_text):
        return "recurring", f"Recurring basis inferred from subscription wording elsewhere on slide {slide.number}."
    if lx.TRANSACTIONAL_RE.search(slide_text):
        return "one_time", f"One-time basis inferred from transactional wording elsewhere on slide {slide.number}."
    if model.primary == "recurring":
        return "recurring", (f"Treated as recurring because the deck describes a subscription model (slide {model.evidence_slide}); "
                             "the recurring vs one-time split is NOT DISCLOSED.")
    if model.primary == "one_time":
        return "one_time", (f"Treated as one-time because the deck describes a transactional model (slide {model.evidence_slide}); "
                            "the recurring vs one-time split is NOT DISCLOSED.")
    return "one_time", "Recurring vs one-time basis NOT DISCLOSED; classified conservatively as one-time until recurring billing is shown."


def _paying_category(basis: str) -> ClaimCategory:
    return C.RECURRING_PAYING_CUSTOMERS if basis == "recurring" else C.ONE_TIME_PAYING_CUSTOMERS


# ---------------------------------------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------------------------------------

def classify(metric: str, text: str, slide: Slide, model: BusinessModel, *, has_money: bool, period_basis: str,
             names: list[str], slide_has_revenue: bool) -> Classification | None:
    t = text
    unpaid = lx.UNPAID_RE.search(t)
    payment = lx.PAYMENT_RE.search(t)
    loi = R["lois"].pattern.search(t)
    pilot = R["pilots"].pattern.search(t) and not CLINICAL_RE.search(t)
    paid_pilot = R["paid_pilots"].pattern.search(t)
    converted = lx.CONVERTED_RE.search(t)
    qualified = R["qualified_pipeline"].pattern.search(t)
    pipeline_words = re.search(r"\b(?:pipeline|potential|opportunit(?:y|ies)|prospective|projected|forecast(?:ed)?|expected)\b", t, re.I)

    def paying(level_note: str | None = None, extra: list[str] | None = None) -> Classification:
        basis, assumption = _revenue_basis(t, slide, model)
        assumptions = ([assumption] if assumption else []) + (extra or [])
        return Classification(_paying_category(basis), 5, "YES", level_note or "Payment language in the claim", assumptions=assumptions)

    if metric in REVENUE_METRICS:
        if not has_money:
            return Classification(C.REVENUE_UNSUPPORTED, 0, "REQUIRES VERIFICATION", "Revenue asserted without a figure",
                                  note="Revenue is asserted but no amount or period is given.")
        if loi:
            return Classification(C.LOI_MOU, 2, "NO", "LOI/MOU wording", misleading=True,
                                  note="A dollar value tied to LOIs/MOUs is described in revenue terms; LOIs are typically non-binding and are not revenue.")
        if pipeline_words:
            return Classification(C.QUALIFIED_PIPELINE if qualified else C.UNQUALIFIED_PIPELINE, 2 if qualified else 1, "NO",
                                  "Pipeline/potential wording", misleading=True,
                                  note="Pipeline or potential value is described with revenue terminology; it is not revenue.")
        if paid_pilot or (pilot and not converted):
            return Classification(C.PAID_PILOT, 4, "YES", "Revenue attributed to pilots", misleading=metric in {"arr", "mrr"},
                                  note="Revenue comes from pilots; pilot fees are not production recurring revenue.")
        if re.search(r"\b(?:contracted|committed|signed|backlog|booked)\b", t, re.I) and not lx.RECOGNIZED_RE.search(t):
            return Classification(C.SIGNED_CONTRACT, 4, "REQUIRES VERIFICATION", "Contracted/committed wording", misleading=True,
                                  note="Contracted or committed value is not recognized revenue until delivered and invoiced.")
        if metric in {"arr", "mrr"}:
            return Classification(C.RECURRING_PAYING_CUSTOMERS, 5, "YES", f"{R[metric].label} figure stated")
        if period_basis == "not_disclosed":
            return Classification(C.REVENUE_UNSUPPORTED, 0, "REQUIRES VERIFICATION", "Revenue figure without a period",
                                  note="The revenue figure has no stated period; it could be cumulative, annual or annualized.")
        result = paying("Revenue figure with a stated period")
        if period_basis == "cumulative":
            result.note = "Cumulative revenue; the current run-rate is NOT DISCLOSED."
        return result

    if metric == "bookings":
        if pipeline_words:
            return Classification(C.UNQUALIFIED_PIPELINE, 1, "NO", "Pipeline wording", misleading=True,
                                  note="Potential bookings are pipeline, not committed value.")
        return Classification(C.PURCHASE_ORDER, 4, "REQUIRES VERIFICATION", "Bookings/contracted value",
                              note="Bookings and contracted value are not recognized revenue.")
    if metric == "gmv":
        return Classification(C.OTHER, 3, "REQUIRES VERIFICATION", "Gross transaction volume",
                              misleading=bool(re.search(r"\brevenue\b", t, re.I)),
                              note="GMV is volume flowing through the platform, not company revenue; take rate and net revenue are needed.")
    if metric == "paid_pilots":
        if loi:
            return Classification(C.LOI_MOU, 2, "NO", "LOI wording", misleading=True, note="Pilot described alongside an LOI; no payment established.")
        return Classification(C.PAID_PILOT, 4, "YES", "Pilot described as paid", note="Pilot fees are not production revenue.")
    if metric == "purchase_orders":
        if DEPOSIT_RE.search(t):
            return Classification(C.PURCHASE_ORDER, 4, "YES", "Deposits/paid pre-orders",
                                  note="Deposits may be refundable; refund and cancellation terms NOT DISCLOSED.")
        if PREORDER_RE.search(t):
            return Classification(C.PURCHASE_ORDER, 4, "REQUIRES VERIFICATION", "Pre-orders/reservations",
                                  note="Pre-orders or reservations may be unpaid or refundable; payment terms NOT DISCLOSED.")
        return Classification(C.PURCHASE_ORDER, 4, "REQUIRES VERIFICATION", "Purchase orders",
                              note="Purchase orders are commitments, not collected revenue; delivery and payment status NOT DISCLOSED.")
    if metric == "contracts":
        if loi:
            return Classification(C.LOI_MOU, 2, "NO", "LOI/MOU wording", misleading=bool(re.search(r"\bcontracts?\b", t, re.I)),
                                  note="An LOI/MOU is described with contract wording; LOIs are typically non-binding.")
        if pilot and not converted:
            return Classification(C.PAID_PILOT if paid_pilot else C.UNPAID_PILOT, 4 if paid_pilot else 3,
                                  "YES" if paid_pilot else "REQUIRES VERIFICATION", "Pilot agreement",
                                  note="The signed agreement covers a pilot, not a production contract.")
        if converted and re.search(r"\b(?:paid|paying|customers?|production|commercial|subscriptions?)\b", converted.group(0), re.I):
            return paying("Pilots converted to paying/production contracts")
        vague = bool(re.search(r"\bcontracted\s+with\b", t, re.I)) and not has_money
        return Classification(C.SIGNED_CONTRACT, 4, "REQUIRES VERIFICATION", "Signed contract wording", misleading=vague,
                              note=("'Contracted with' does not establish contract value, term or whether revenue has started." if vague
                                    else "Contract value, term and revenue start date are needed to treat this as revenue."))
    if metric == "units_sold":
        if SOLD_RE.search(t):
            return paying("Units sold")
        if ORDERS_RE.search(t):
            return paying("Orders placed or fulfilled",
                          extra=["Orders treated as paid purchases; refunds, discounts and free orders NOT DISCLOSED."])
        return Classification(C.OTHER, 0, "REQUIRES VERIFICATION", "Units shipped/deployed",
                              note="Units shipped or deployed are not necessarily sold; payment status NOT DISCLOSED.")
    if metric in {"repeat", "expansion"}:
        return paying("Repeat purchases" if metric == "repeat" else "Expansion revenue")
    if metric == "revenue_retention":
        if re.search(r"\b(?:user|cohort|D\d+)\s+retention\b", t, re.I):
            return Classification(C.USAGE, 1, "NO", "User retention")
        return Classification(C.RECURRING_PAYING_CUSTOMERS, 5, "YES", "Revenue/logo retention or renewals")
    if metric == "churn":
        if re.search(r"\b(?:customer|logo|revenue|MRR|ARR|account|subscriber)s?\b", t, re.I) or model.primary == "recurring":
            return Classification(C.RECURRING_PAYING_CUSTOMERS, 5, "YES", "Customer/revenue churn disclosed")
        return Classification(C.USAGE, 1, "NO", "User churn")
    if metric == "paying_customers":
        if pilot and not converted:
            return Classification(C.PAID_PILOT if paid_pilot else C.UNPAID_PILOT, 4 if paid_pilot else 3,
                                  "YES" if paid_pilot else "REQUIRES VERIFICATION", "Pilots counted within paying customers", misleading=True,
                                  note="Pilot accounts appear to be counted as paying customers.")
        if loi:
            return Classification(C.LOI_MOU, 2, "NO", "LOIs counted with customers", misleading=True,
                                  note="LOI counterparties appear to be counted as paying customers.")
        return paying("Customers described as paying")
    if metric == "lois":
        if converted:
            return paying("LOIs converted") if re.search(r"\b(?:paid|paying|customers?)\b", converted.group(0), re.I) else \
                Classification(C.SIGNED_CONTRACT, 4, "REQUIRES VERIFICATION", "LOIs converted to contracts")
        binding = BINDING_RE.search(t.replace(loi.group(0), "") if loi else t)
        return Classification(C.LOI_MOU, 2, "NO", "LOI/MOU", misleading=bool(binding),
                              note=("LOIs are described with contract, customer, order or revenue language; LOIs are typically non-binding."
                                    if binding else "LOIs/MOUs signal intent only; binding status, volumes and pricing NOT DISCLOSED."))
    if metric == "pilots":
        if CLINICAL_RE.search(t):
            return None
        if converted:
            if re.search(r"\b(?:paid|paying|customers?|production|commercial|subscriptions?)\b", converted.group(0), re.I):
                return paying("Pilots converted to paying customers")
            return Classification(C.SIGNED_CONTRACT, 4, "REQUIRES VERIFICATION", "Pilots converted to contracts")
        misleading = bool(re.search(r"\b(?:customers?|clients?)\b", t, re.I))
        note = "Pilot participants are described as customers." if misleading else None
        if unpaid:
            return Classification(C.UNPAID_PILOT, 3, "NO", "Pilot described as unpaid/free", misleading=misleading, note=note)
        return Classification(C.UNPAID_PILOT, 3, "REQUIRES VERIFICATION", "Pilot/trial (payment not stated)", misleading=misleading,
                              note=note or "Payment status NOT DISCLOSED; treated as unpaid.")
    if metric == "qualified_pipeline":
        return Classification(C.QUALIFIED_PIPELINE, 2, "NO", "Qualified pipeline wording",
                              misleading=bool(re.search(r"\b(?:revenue|ARR|bookings)\b", t, re.I)),
                              note="Qualification criteria, stage weighting and historical conversion NOT DISCLOSED.")
    if metric == "pipeline":
        misleading = bool(re.search(r"\b(?:revenue|ARR|bookings)\b", t, re.I))
        return Classification(C.UNQUALIFIED_PIPELINE, 1, "NO", "Pipeline/discussions wording", misleading=misleading,
                              note=("Pipeline is described with revenue terminology; it is not revenue." if misleading else
                                    "Pipeline is unqualified: stage definitions, weighting and conversion NOT DISCLOSED."))
    if metric == "partnerships":
        if payment:
            return paying("Partnership with payment language")
        return Classification(C.PARTNERSHIP, 2, "NO", "Partnership wording",
                              note="No revenue, volume or commercial terms are attributed to the partnership.")
    if metric in {"logos", "working_with"}:
        if pilot and not converted:
            return Classification(C.UNPAID_PILOT, 3, "REQUIRES VERIFICATION", "Named organizations in pilots", misleading=metric == "logos",
                                  note="Organizations listed as customers are in pilots.")
        if loi:
            return Classification(C.LOI_MOU, 2, "NO", "Named organizations with LOIs", misleading=True,
                                  note="Organizations listed as customers have LOIs, not contracts.")
        if payment and not lx.POTENTIAL_RE.search(t):
            return paying("Named customers with payment language")
        if metric == "working_with":
            return Classification(C.OTHER, 0, "REQUIRES VERIFICATION", "'Working with' relationship", misleading=True,
                                  note="'Working with' does not say whether the relationship is paid, a pilot, an LOI or informal.")
        extra = " The same slide reports revenue, but these names are not tied to it." if slide_has_revenue else ""
        return Classification(C.OTHER, 0, "REQUIRES VERIFICATION", "Names/logos presented as customers", misleading=True,
                              note="Organizations are presented as customers without stating the commercial relationship "
                                   "(paid, pilot, LOI or free)." + extra)
    if metric == "customers":
        if pilot and not converted:
            return Classification(C.PAID_PILOT if paid_pilot else C.UNPAID_PILOT, 4 if paid_pilot else 3,
                                  "YES" if paid_pilot else "REQUIRES VERIFICATION", "Customers described as pilots", misleading=True,
                                  note="Pilot participants are counted or described as customers.")
        if loi:
            return Classification(C.LOI_MOU, 2, "NO", "Customers described with LOIs", misleading=True,
                                  note="LOI counterparties are counted or described as customers.")
        if payment and not lx.POTENTIAL_RE.search(t):
            return paying("Customer count with payment language")
        if USAGE_VERB_RE.search(t):
            return Classification(C.USAGE, 3, "REQUIRES VERIFICATION", "Deployed/used at identifiable organizations",
                                  note="Usage at organizations is shown, but payment status NOT DISCLOSED.")
        if slide_has_revenue:
            return paying("Customer count on the revenue slide", extra=[
                f"Customer count treated as revenue-generating because it appears alongside a revenue figure on slide {slide.number}; "
                "per-customer payment status NOT DISCLOSED."])
        enterprise = bool(re.search(r"\b(?:fortune\s+\d+|enterprise)\b", t, re.I))
        return Classification(C.OTHER, 0, "REQUIRES VERIFICATION", "Customer count without payment status", misleading=enterprise,
                              note="Customer count without payment status; it may include pilots, free users or LOIs.")
    if metric == "active_users":
        return Classification(C.USAGE, 1, "REQUIRES VERIFICATION" if payment else "NO", "Active users",
                              note="Active-user definition, retention and monetization NOT DISCLOSED.")
    if metric == "waitlist":
        return Classification(C.USERS, 2, "NO", "Waitlist", note="Waitlist sign-ups carry no purchase commitment; conversion NOT DISCLOSED.")
    if metric in {"downloads", "users"}:
        subscribers = re.search(r"\bsubscribers\b", t, re.I)
        cumulative = bool(CUMULATIVE_RE.search(t)) or metric == "downloads" or bool(re.search(r"\bregistered|sign[- ]?ups?|registrations\b", t, re.I))
        return Classification(C.USERS, 1, "REQUIRES VERIFICATION" if subscribers and model.primary == "recurring" else "NO",
                              "Users/downloads/registrations",
                              note=("Cumulative/registered figure; active users and retention NOT DISCLOSED." if cumulative
                                    else "Active vs cumulative users NOT DISCLOSED."))
    if metric == "usage":
        identifiable = bool(names) or (bool(re.search(rf"\b(?:{lx.ENTITY_NOUNS})\b", t, re.I)) and bool(USAGE_VERB_RE.search(t)))
        return Classification(C.USAGE, 3 if identifiable else 1, "REQUIRES VERIFICATION" if identifiable else "NO",
                              "Usage at identifiable organizations" if identifiable else "Usage/engagement statistic",
                              note="Usage does not establish payment." if identifiable else "Engagement statistic; link to retention or revenue NOT DISCLOSED.")
    if metric == "growth":
        if re.search(r"\b(?:revenue|ARR|MRR|sales|bookings)\b", t, re.I):
            return Classification(C.REVENUE_UNSUPPORTED, 0, "REQUIRES VERIFICATION", "Revenue growth rate without base",
                                  note="A growth rate is given without starting and ending values.")
        if re.search(rf"\b(?:{lx.USER_NOUNS})\b", t, re.I):
            return Classification(C.USERS, 1, "NO", "User growth rate", note="User growth rate without base values.")
        return Classification(C.OTHER, 0, "REQUIRES VERIFICATION", "Growth statement",
                              note="Growth is asserted without the underlying metric, starting value or period.")
    if metric == "grants_awards":
        return Classification(C.OTHER, 1, "NO", "Grants/awards", note="Grants, awards and accelerators are not customer demand.")
    return None


def lexical_level_cap(text: str) -> int:
    """Maximum evidence level the wording of a quote can support (used to cap Claude's proposals)."""
    t = text
    if R["lois"].pattern.search(t) and not lx.CONVERTED_RE.search(t):
        return 2
    if re.search(r"\b(?:pipeline|potential|prospective|opportunit(?:y|ies)|in\s+(?:discussions?|talks|negotiations?))\b", t, re.I) \
            and not lx.CONVERTED_RE.search(t):
        return 2
    if R["pilots"].pattern.search(t) and not R["paid_pilots"].pattern.search(t) and not lx.CONVERTED_RE.search(t):
        return 3
    if lx.UNPAID_RE.search(t):
        return 3
    if lx.PAYMENT_RE.search(t) and not lx.POTENTIAL_RE.search(t):
        return 5
    if any(R[k].pattern.search(t) for k in ("paid_pilots", "purchase_orders", "contracts", "bookings")):
        return 4
    if any(R[k].pattern.search(t) for k in ("pilots", "usage", "gmv")):
        return 3
    if any(R[k].pattern.search(t) for k in ("qualified_pipeline", "partnerships", "waitlist")):
        return 2
    return 1


# ---------------------------------------------------------------------------------------------------------
# Claim assembly
# ---------------------------------------------------------------------------------------------------------

def _is_material(metric: str, text: str, value: float | None, names: list[str], unit: Unit, money_value: float | None) -> bool:
    title = unit.slide.title or ""
    traction_slide = bool(lx.TRACTION_TITLE_RE.search(title))
    if unit.origin in {"name_list", "image_slide"}:
        return True
    if metric in REVENUE_METRICS and money_value is None:
        return bool(REVENUE_ASSERTION_RE.search(text)) and not REVENUE_DESCRIPTOR_RE.search(text) \
            and not R["concentration"].pattern.search(text)
    if metric in COUNT_REQUIRED and value is None and not names:
        return False
    if metric == "customers" and value is not None and not (RELATIONSHIP_VERB_RE.search(text) or lx.FIRST_PERSON_RE.search(text)
                                                             or re.search(r"\b(?:customers?|clients?|accounts)\b", text, re.I)
                                                             or unit.origin in {"kpi", "table"}):
        return False
    if metric == "pilots" and value is None and not names and not re.search(
            r"\b(?:paid|running|completed|ongoing|live|active|launched|signed|with|at|pilot\s+programs?)\b", text, re.I):
        return False
    if metric == "partnerships" and value is None and not names and not re.search(
            r"\bpartnered\s+with|\bpartnerships?\s+with|\bpartners\s+(?:include|including)|\bstrategic\s+partner|\bsigned\b|\bexclusive\b", text, re.I):
        return False
    if metric == "pipeline" and value is None and not names and not re.search(r"\bpipeline\b", text, re.I) \
            and not (traction_slide and INTEREST_RE.search(text)):
        return False
    if metric == "growth" and value is None and not re.search(r"\b(?:doubled|tripled)\b", text, re.I) \
            and not (traction_slide and re.search(r"\bgrow\w*\b", text, re.I)):
        return False
    if metric == "grants_awards" and value is None and not re.search(r"\b(?:won|awarded|received|secured|selected)\b", text, re.I):
        return False
    if metric == "usage" and value is None and not names and not USAGE_VERB_RE.search(text):
        return False
    if metric in {"revenue_retention", "churn", "repeat", "expansion"} and value is None and not re.search(r"\brenew(?:ed|als?)\b", text, re.I):
        return False
    return True


def _primary_metrics(detected: list[tuple[str, re.Match[str]]], text: str) -> list[tuple[str, re.Match[str]]]:
    """One claim per distinct demand metric that carries its own figure; otherwise the highest-priority metric."""
    demand = [(k, m) for k, m in detected if R[k].demand_claim]
    if not demand:
        return []
    ordered = sorted(demand, key=lambda km: lx.PRIMARY_ORDER.index(km[0]) if km[0] in lx.PRIMARY_ORDER else 99)
    keys = {k for k, _ in ordered}
    primary = [ordered[0]]
    used_counts: set[float] = set()
    first_count = find_count(text, R[ordered[0][0]].count_nouns) if R[ordered[0][0]].count_nouns else None
    if first_count:
        used_counts.add(first_count.value)
    for key, match in ordered[1:]:
        rule = R[key]
        if key in {"customers", "users", "growth", "usage", "working_with", "partnerships", "logos"} and primary[0][0] in REVENUE_METRICS | {"paying_customers"}:
            continue
        if key == "customers" and keys & RELATIONAL_METRICS:
            continue
        if key == "users" and keys & {"waitlist", "downloads", "active_users"}:
            continue
        count = find_count(text, rule.count_nouns) if rule.count_nouns else None
        if count and count.value not in used_counts and key in {"pilots", "paid_pilots", "lois", "contracts", "paying_customers", "customers",
                                                                 "purchase_orders", "active_users", "downloads", "users", "waitlist",
                                                                 "qualified_pipeline", "pipeline", "partnerships", "units_sold"}:
            primary.append((key, match))
            used_counts.add(count.value)
    growth = next(((k, m) for k, m in ordered if k == "growth"), None)
    if growth and growth not in primary and primary[0][0] not in REVENUE_METRICS | {"paying_customers"} \
            and (find_percents(text) or find_multiples(text) or re.search(r"\b(?:doubled|tripled)\b", text, re.I)):
        primary.append(growth)  # e.g. "Users grew 300%": the users metric has no count, the growth rate is the claim
    return primary


def extract_claims(deck: DeckDocument, model: BusinessModel, today: date) -> ClaimExtraction:
    from traction_validation.analysis.questions import claim_question

    extraction = ClaimExtraction()
    raw: list[TractionClaim] = []
    seen: dict[tuple, int] = {}
    seen_classified: set[tuple] = set()
    for slide in deck.slides:
        title = slide.title or ""
        if lx.SKIP_TITLE_RE.search(title):
            continue
        slide_text = " ".join([title, *slide.statements])
        if PRE_REVENUE_RE.search(slide_text):
            extraction.pre_revenue_slides.append(slide.number)
        for statement in slide.statements:
            for match in lx.TESTIMONIAL_RE.finditer(statement):
                extraction.testimonials.append(SourceRef(slide=slide.number, excerpt=excerpt_of(match.group(0))))
        slide_has_revenue = any(find_money(s) and (R["arr"].pattern.search(s) or R["mrr"].pattern.search(s) or R["revenue"].pattern.search(s))
                                and not lx.POTENTIAL_RE.search(s) and not lx.FORECAST_RE.search(s) for s in slide.statements)

        for unit in _slide_units(slide, today, extraction):
            text = clean_text(unit.text)
            if len(text) < 3 or PRE_REVENUE_RE.search(text):
                continue
            if unit.origin == "statement" and normalize_for_match(text) == normalize_for_match(title) and not re.search(r"\d", text):
                continue  # a slide title repeated as body text (common in PDF extraction) is not a claim
            current, forward = (text, None) if unit.origin in {"name_list", "image_slide", "table"} else forecast_split(text, title, today)
            if forward:
                detected_forward = [k for k, _ in _detect_metrics(forward) if R[k].demand_claim or R[k].key in {"pricing"}]
                if detected_forward:
                    money = find_money(forward)
                    extraction.forecasts.append(ForecastItem(slide=slide.number, excerpt=excerpt_of(forward),
                                                             metric=detected_forward[0], value_text=fmt_money(money[0].value) if money else None))
            if not current or is_context_only(current, title):
                continue
            detected = _detect_metrics(current)
            if unit.origin in {"name_list", "image_slide"}:
                list_metric = next((m for p, m in _LIST_TITLE_RULES if p.search(title)), "logos")
                detected = [(list_metric, R[list_metric].pattern.search(title) or re.search(r".", title))] + \
                           [d for d in detected if d[0] != list_metric]
            for key, match in detected:
                rule = R[key]
                if rule.demand_claim:
                    continue
                value_text, value, _, *_rest = _value_for(key, current, match)
                if key == "channels" or value_text or key in {"concentration", "conversion_rate"}:
                    extraction.supporting.append(SupportingMetric(key=key, label=rule.label, value_text=value_text, value=value,
                                                                  slide=slide.number, excerpt=excerpt_of(current), in_notes=unit.in_notes))
            for key, match in _primary_metrics(detected, current):
                rule = R[key]
                names = unit.names or extract_names(current)
                value_text, value, unit_kind, money_value, count_value, currency_assumed = _value_for(key, current, match)
                if value is None and names and key in {"logos", "customers", "pilots", "partnerships", "lois", "working_with", "pipeline",
                                                        "paying_customers", "contracts", "paid_pilots"}:
                    value_text, value, unit_kind, count_value = f"{len(names)} named", float(len(names)), "count", float(len(names))
                if not _is_material(key, current, value, names, unit, money_value):
                    continue
                period, basis, assumptions = _period_for(key, current, slide)
                result = classify(key, current, slide, model, has_money=money_value is not None, period_basis=basis, names=names,
                                  slide_has_revenue=slide_has_revenue)
                if result is None:
                    continue
                classified_key = (slide.number, result.category, round(value, 2) if value is not None else None, normalize_for_match(current)[:80])
                if classified_key in seen_classified:
                    continue
                if unit.origin == "image_slide":
                    result.note = (result.note or "") + " Names appear only as images and could not be read."
                    extraction.logo_slides.append(slide.number)
                if currency_assumed:
                    assumptions.append(f"'{value_text}' has no currency symbol; USD assumed.")
                materiality = rule.materiality + (1.5 if value is not None else 0) + (1 if lx.TRACTION_TITLE_RE.search(title) else 0) \
                    + (0.5 if slide.number <= 3 else 0) - (1.5 if unit.in_notes else 0) + (0.5 if result.misleading else 0) \
                    - (2.5 if unit.origin == "table" else 0)
                dedup_key = (slide.number, key, round(value, 2) if value is not None else normalize_for_match(current)[:60])
                if dedup_key in seen:
                    existing = raw[seen[dedup_key]]
                    if len(current) > len(existing.claim) and not unit.in_notes:
                        existing.claim = current
                    continue
                claim = TractionClaim(
                    id="", claim=current, slide=slide.number, slides=[slide.number], slide_title=title, in_notes=unit.in_notes,
                    metric=key, metric_label=rule.label, value_text=value_text, value=value, unit=unit_kind,
                    money_value=money_value, count_value=count_value, currency_assumed=currency_assumed,
                    time_period=period, period_basis=basis, counterparties=names,
                    supporting_evidence=[EvidenceItem(slide=slide.number, excerpt=excerpt_of(current), relation="stated", in_notes=unit.in_notes)],
                    category=result.category, category_label=CATEGORY_LABELS[result.category], evidence_level=result.level,
                    evidence_level_name=LEVEL_NAMES[result.level], paying_demand=result.paying, misleading_terminology=result.misleading,
                    terminology_note=result.note, diligence_question="", confidence=Confidence.MEDIUM,
                    assumptions=assumptions + result.assumptions, classification_basis=result.basis, source="rules",
                    materiality=round(materiality, 2))
                seen[dedup_key] = len(raw)
                seen_classified.add(classified_key)
                raw.append(claim)

    raw.sort(key=lambda c: (c.slide, c.in_notes))
    for number, claim in enumerate(raw, start=1):
        claim.id = f"C{number:02d}"
        claim.diligence_question = claim_question(claim)
    extraction.claims = raw
    extraction.logo_slides = sorted(set(extraction.logo_slides))
    return extraction


def build_claim(*, claim_id: str, text: str, slide: Slide, metric: str, model: BusinessModel, deck: DeckDocument,
                names: list[str] | None = None, source: str = "llm", in_notes: bool = False) -> TractionClaim | None:
    """Construct and classify a claim for an arbitrary verified quote (used for Claude proposals)."""
    from traction_validation.analysis.questions import claim_question

    rule = R.get(metric)
    if rule is None or not rule.demand_claim:
        return None
    anchor = rule.pattern.search(text) or re.search(r".", text)
    names = names if names is not None else extract_names(text)
    value_text, value, unit_kind, money_value, count_value, currency_assumed = _value_for(metric, text, anchor)
    if value is None and names:
        value_text, value, unit_kind, count_value = f"{len(names)} named", float(len(names)), "count", float(len(names))
    period, basis, assumptions = _period_for(metric, text, slide)
    slide_has_revenue = any(find_money(s) and (R["arr"].pattern.search(s) or R["revenue"].pattern.search(s)) and not lx.POTENTIAL_RE.search(s)
                            for s in slide.statements)
    result = classify(metric, text, slide, model, has_money=money_value is not None, period_basis=basis, names=names,
                      slide_has_revenue=slide_has_revenue)
    if result is None:
        return None
    claim = TractionClaim(
        id=claim_id, claim=text, slide=slide.number, slides=[slide.number], slide_title=slide.title, in_notes=in_notes, metric=metric,
        metric_label=rule.label, value_text=value_text, value=value, unit=unit_kind, money_value=money_value, count_value=count_value,
        currency_assumed=currency_assumed, time_period=period, period_basis=basis, counterparties=names,
        supporting_evidence=[EvidenceItem(slide=slide.number, excerpt=excerpt_of(text), relation="stated", in_notes=in_notes)],
        category=result.category, category_label=CATEGORY_LABELS[result.category], evidence_level=result.level,
        evidence_level_name=LEVEL_NAMES[result.level], paying_demand=result.paying, misleading_terminology=result.misleading,
        terminology_note=result.note, diligence_question="", confidence=Confidence.MEDIUM, assumptions=assumptions + result.assumptions,
        classification_basis=result.basis, source=source,
        materiality=round(rule.materiality + (1.5 if value is not None else 0) + (1 if lx.TRACTION_TITLE_RE.search(slide.title or "") else 0), 2))
    claim.diligence_question = claim_question(claim)
    return claim


def apply_level(claim: TractionClaim, category: ClaimCategory, level: int, paying: str, basis: str, note: str | None = None) -> None:
    claim.category = category
    claim.category_label = CATEGORY_LABELS[category]
    claim.evidence_level = level
    claim.evidence_level_name = LEVEL_NAMES[level]
    claim.paying_demand = paying  # type: ignore[assignment]
    claim.classification_basis = basis
    if note:
        claim.terminology_note = note


__all__ = ["ClaimExtraction", "extract_claims", "build_claim", "classify", "lexical_level_cap", "forecast_split", "extract_names",
           "apply_level", "Number"]
