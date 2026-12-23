"""Revenue quality test: what the deck establishes about revenue, and whether ARR/MRR reconciles with other figures.

Calculations are only performed when the deck supplies every input; each calculation lists its assumptions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from traction_validation.analysis import lexicon as lx
from traction_validation.analysis.numbers import find_money, fmt_count, fmt_money
from traction_validation.config import Thresholds
from traction_validation.extractors.base import DeckDocument
from traction_validation.models.schemas import (ClaimCategory, CustomerEvidence, IssueStatus, NOT_DISCLOSED, Reconciliation,
                                                RevenueEvidence, RevenueFigure, RevenueQualityItem, SupportingMetric, TimeSeries,
                                                TractionClaim)

C = ClaimCategory
REVENUE_SERIES_RE = re.compile(r"\b(?:revenue|ARR|MRR|sales|bookings)\b", re.I)
GROWTH_BASE_RE = re.compile(r"\bfrom\b.{0,40}\bto\b|\bup\s+from\b|\bcompared\s+(?:to|with)\b|\bvs\.?\b|\b(?:twelve|12)\s+months\s+(?:earlier|ago|prior)\b"
                            r"|\ba\s+year\s+(?:ago|earlier)\b|\bprior\s+year\b|\blast\s+year\b", re.I)
PER_UNIT_RE = re.compile(r"\bper[\s-]+(seat|user|location|site|bed|provider|license|unit|device|student|member|employee|vehicle|store|facility|door|acre|hectare|field|head|animal|truck)\b"
                         r"|/\s?(seat|user|location|site|unit|device|student|member)\b", re.I)
MONTHLY_RE = re.compile(r"\bper\s+month\b|/\s?mo(?:nth)?\b|\bmonthly\b|\ba\s+month\b|\bMRR\b", re.I)
ANNUAL_RE = re.compile(r"\bper\s+year\b|/\s?(?:yr|year)\b|\bannual(?:ly)?\b|\bACV\b|\ba\s+year\b|\bper\s+annum\b|average\s+contract\s+value", re.I)
RANGE_RE = re.compile(r"\$\s?[\d.,]+\s?[kKmM]?\s?(?:-|–|to)\s?\$?\s?[\d.,]+\s?[kKmM]?")
AVERAGE_RE = re.compile(r"\b(?:ACV|average|avg\.?|ARPA|ARPU|typical|approximately|about|~)\b", re.I)


@dataclass
class Price:
    low: float
    high: float
    per_unit: str | None
    slide: int
    text: str
    is_average: bool


def _parse_price(metric: SupportingMetric) -> Price | None:
    text = metric.excerpt
    money = find_money(text)
    if not money:
        return None
    unit = PER_UNIT_RE.search(text)
    per_unit = (unit.group(1) or unit.group(2)).lower() if unit else None
    if MONTHLY_RE.search(text):
        factor = 12.0
    elif ANNUAL_RE.search(text):
        factor = 1.0
    else:
        return None
    if RANGE_RE.search(text) and len(money) >= 2:
        low, high = sorted((money[0].value, money[1].value))
    else:
        low = high = money[0].value
    return Price(low * factor, high * factor, per_unit, metric.slide, text, bool(AVERAGE_RE.search(text)))


def _year(text: str) -> int | None:
    found = re.findall(r"(?:19|20)\d{2}", text or "")
    return int(found[-1]) if found else None


def _figure_kind(claim: TractionClaim) -> str | None:
    if claim.money_value is None:
        return None
    if claim.category in {C.LOI_MOU, C.QUALIFIED_PIPELINE, C.UNQUALIFIED_PIPELINE, C.PARTNERSHIP}:
        return None
    if claim.category == C.PAID_PILOT:
        return "pilot_revenue"
    if claim.category == C.SIGNED_CONTRACT:
        return "contracted"
    if claim.metric in {"arr", "mrr", "revenue", "bookings", "gmv"}:
        return claim.metric
    return None


def _status(item: str, status: str, detail: str, slides: list[int] | None = None) -> RevenueQualityItem:
    return RevenueQualityItem(attribute=item, status=status, detail=detail, slides=sorted(set(slides or [])))  # type: ignore[arg-type]


def _ratio_status(ratio: float, thresholds: Thresholds) -> IssueStatus:
    if abs(ratio - 1) <= thresholds.reconcile_clear:
        return IssueStatus.CLEAR
    if ratio > 1 + thresholds.reconcile_red or ratio < 1 / (1 + thresholds.reconcile_red):
        return IssueStatus.RED_FLAG
    return IssueStatus.VERIFY


def has_growth_base(claims: list[TractionClaim], figures: list[RevenueFigure], series: list[TimeSeries]) -> tuple[bool, list[int]]:
    for claim in claims:
        if claim.metric in {"arr", "mrr", "revenue"} and len(find_money(claim.claim)) >= 2 and GROWTH_BASE_RE.search(claim.claim):
            return True, [claim.slide]
    by_kind: dict[str, set[str]] = {}
    slides: dict[str, list[int]] = {}
    for figure in figures:
        if figure.kind in {"arr", "mrr", "revenue"} and figure.period != NOT_DISCLOSED:
            by_kind.setdefault(figure.kind, set()).add(figure.period.lower())
            slides.setdefault(figure.kind, []).append(figure.slide)
    for kind, periods in by_kind.items():
        if len(periods) >= 2:
            return True, slides[kind]
    for s in series:
        actual = [p for p in s.points if not p.is_forecast]
        if REVENUE_SERIES_RE.search(s.label) and len(actual) >= 2:
            return True, [s.slide]
    return False, []


def build_revenue_evidence(claims: list[TractionClaim], supporting: list[SupportingMetric], customers: CustomerEvidence,
                           series: list[TimeSeries], thresholds: Thresholds, pre_revenue_slides: list[int],
                           deck: DeckDocument | None = None) -> RevenueEvidence:
    evidence = RevenueEvidence()
    for claim in claims:
        kind = _figure_kind(claim)
        if kind:
            evidence.figures.append(RevenueFigure(kind=kind, value=claim.money_value, value_text=fmt_money(claim.money_value),  # type: ignore[arg-type]
                                                  period=claim.time_period, period_basis=claim.period_basis, slide=claim.slide,
                                                  excerpt=claim.claim[:240], claim_id=claim.id))
    revenue_claims = [c for c in claims if c.metric in {"arr", "mrr", "revenue"} and c.category not in
                      {C.LOI_MOU, C.QUALIFIED_PIPELINE, C.UNQUALIFIED_PIPELINE}]
    evidence.revenue_claimed = bool(revenue_claims) or any(f.kind in {"pilot_revenue", "contracted"} for f in evidence.figures)
    if not evidence.revenue_claimed:
        detail = "No revenue is claimed" + (f"; the deck describes the company as pre-revenue (slide {pre_revenue_slides[0]})."
                                            if pre_revenue_slides else ".")
        evidence.quality_tests = [_status("Revenue claimed", "NOT DISCLOSED", detail, pre_revenue_slides)]
        return evidence

    arr = [c for c in claims if c.metric == "arr" and c.category == C.RECURRING_PAYING_CUSTOMERS and c.money_value]
    mrr = [c for c in claims if c.metric == "mrr" and c.category == C.RECURRING_PAYING_CUSTOMERS and c.money_value]
    dated_revenue = [c for c in claims if c.metric == "revenue" and c.category in {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}
                     and c.money_value and c.period_basis in {"period", "point_in_time"}]

    def latest(items: list[TractionClaim]) -> TractionClaim:
        return max(items, key=lambda c: (_year(c.time_period) or 0, c.time_period != NOT_DISCLOSED, c.materiality))

    arr_claim = latest(arr) if arr else None
    mrr_claim = latest(mrr) if mrr else None
    if arr_claim:
        evidence.annualized_revenue = arr_claim.money_value
        evidence.annualized_basis = f"ARR stated on slide {arr_claim.slide}"
    elif mrr_claim:
        evidence.annualized_revenue = mrr_claim.money_value * 12  # type: ignore[operator]
        evidence.annualized_basis = f"MRR on slide {mrr_claim.slide} × 12 (calculation)"
    elif dated_revenue:
        best = latest(dated_revenue)
        period = best.time_period
        factor, note = 1.0, "annual/LTM revenue as stated"
        if re.search(r"\bQ[1-4]\b", period, re.I):
            factor, note = 4.0, "quarterly revenue × 4 (assumes a flat run-rate)"
        elif re.search(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", period, re.I) and not re.search(r"\bas of\b", period, re.I):
            factor, note = 12.0, "monthly revenue × 12 (assumes a flat run-rate)"
        elif re.search(r"\bYTD\b|year[- ]to[- ]date|H[12]", period, re.I):
            factor, note = 1.0, "year-to-date figure (not annualized; understates run-rate)"
        evidence.annualized_revenue = best.money_value * factor  # type: ignore[operator]
        evidence.annualized_basis = f"Revenue for {period} on slide {best.slide}: {note}"

    # --- reconciliations ------------------------------------------------------------------------------
    if arr_claim and mrr_claim:
        ratio = arr_claim.money_value / (mrr_claim.money_value * 12)  # type: ignore[operator]
        status = IssueStatus.CLEAR if abs(ratio - 1) <= thresholds.mrr_arr_tolerance else \
            IssueStatus.VERIFY if abs(ratio - 1) <= 2 * thresholds.mrr_arr_tolerance else IssueStatus.RED_FLAG
        evidence.reconciliations.append(Reconciliation(
            description=f"ARR {fmt_money(arr_claim.money_value)} (S{arr_claim.slide}) vs MRR {fmt_money(mrr_claim.money_value)} × 12 (S{mrr_claim.slide})",
            claimed=fmt_money(arr_claim.money_value), implied=fmt_money(mrr_claim.money_value * 12), ratio=round(ratio, 2), status=status,  # type: ignore[operator]
            assumptions=["ARR = MRR × 12", f"Tolerance ±{thresholds.mrr_arr_tolerance:.0%}"], slides=[arr_claim.slide, mrr_claim.slide]))

    prices = [p for p in (_parse_price(m) for m in supporting if m.key == "pricing") if p]
    recurring_claim = arr_claim or mrr_claim
    claimed_annual = (arr_claim.money_value if arr_claim else mrr_claim.money_value * 12) if recurring_claim else None  # type: ignore[union-attr,operator]
    count = customers.paying_customer_count
    count_basis = customers.paying_customer_basis
    count_slide = None
    count_assumption = None
    if count is None and customers.customer_counts:
        largest = max(customers.customer_counts, key=lambda f: f.value)
        count, count_slide = int(largest.value), largest.slide
        count_assumption = (f"Treats all {count} customers on slide {largest.slide} as paying (payment status NOT DISCLOSED), "
                            "which gives the maximum ARR they could support")
    elif count is not None:
        match = re.search(r"slide (\d+)", count_basis)
        count_slide = int(match.group(1)) if match else None

    if recurring_claim and count:
        acv = claimed_annual / count  # type: ignore[operator]
        evidence.implied_acv = f"≈{fmt_money(acv)} per customer per year ({fmt_money(claimed_annual)} ÷ {fmt_count(count)} customers; calculation)"
        price = next((p for p in prices if p.per_unit is None and p.is_average), None) or next((p for p in prices if p.per_unit is None), None)
        unit_price = next((p for p in prices if p.per_unit), None)
        slides = [s for s in (recurring_claim.slide, count_slide) if s]
        if price:
            implied_low, implied_high = count * price.low, count * price.high
            if implied_low <= claimed_annual <= implied_high:  # type: ignore[operator]
                ratio = 1.0
            else:
                ratio = claimed_annual / implied_high if claimed_annual > implied_high else claimed_annual / implied_low  # type: ignore[operator]
            status = _ratio_status(ratio, thresholds)
            implied = fmt_money(implied_low) if implied_low == implied_high else f"{fmt_money(implied_low)}–{fmt_money(implied_high)}"
            price_text = fmt_money(price.low) if price.low == price.high else f"{fmt_money(price.low)}–{fmt_money(price.high)}"
            assumptions = [f"Each customer pays the annualized price of {price_text} stated on slide {price.slide}",
                           f"Reconciliation tolerance ±{thresholds.reconcile_clear:.0%} (clear) / ×{1 + thresholds.reconcile_red:.1f} (red flag)"]
            if count_assumption:
                assumptions.insert(0, count_assumption)
            evidence.reconciliations.append(Reconciliation(
                description=(f"{recurring_claim.metric.upper()} {recurring_claim.value_text} (S{recurring_claim.slide}) vs {fmt_count(count)} customers"
                             f"{f' (S{count_slide})' if count_slide else ''} × {price_text}/yr (S{price.slide})"),
                claimed=fmt_money(claimed_annual), implied=implied, ratio=round(ratio, 2), status=status, assumptions=assumptions,
                slides=sorted(set(slides + [price.slide]))))
        elif unit_price:
            evidence.reconciliations.append(Reconciliation(
                description=(f"{recurring_claim.metric.upper()} {recurring_claim.value_text} (S{recurring_claim.slide}) vs {fmt_count(count)} customers "
                             f"priced per {unit_price.per_unit} (S{unit_price.slide})"),
                claimed=fmt_money(claimed_annual), implied=NOT_DISCLOSED, status=IssueStatus.VERIFY,
                assumptions=[f"Pricing is per {unit_price.per_unit}; {unit_price.per_unit} counts per customer are NOT DISCLOSED, so ARR cannot be rebuilt"],
                slides=sorted(set(slides + [unit_price.slide]))))

    # --- quality tests ---------------------------------------------------------------------------------
    tests: list[RevenueQualityItem] = []
    rev_figures = [f for f in evidence.figures if f.kind in {"arr", "mrr", "revenue"}]
    dated = [f for f in rev_figures if f.period != NOT_DISCLOSED and "slide-level" not in f.period and f.period_basis != "cumulative"]
    if dated:
        tests.append(_status("Revenue period", "DISCLOSED", "; ".join(f"{f.value_text} {f.kind.upper() if f.kind != 'revenue' else 'revenue'}: {f.period}"
                                                                   for f in dated[:3]), [f.slide for f in dated]))
    elif rev_figures:
        tests.append(_status("Revenue period", "REQUIRES VERIFICATION", "Revenue figures are undated, slide-level dated or cumulative.",
                             [f.slide for f in rev_figures]))
    else:
        tests.append(_status("Revenue period", "NOT DISCLOSED", "Revenue is referenced without a figure and period."))

    recognized = [c for c in revenue_claims if lx.RECOGNIZED_RE.search(c.claim)]
    if not recognized and deck is not None:
        for c in revenue_claims:
            slide = deck.slide(c.slide)
            if slide and lx.RECOGNIZED_RE.search(" ".join([slide.title, *slide.statements])):
                recognized.append(c)
    contracted = [f for f in evidence.figures if f.kind in {"contracted", "bookings"}]
    if recognized:
        tests.append(_status("Recognized vs contracted", "DISCLOSED", "Revenue is described as recognized/invoiced/audited.", [c.slide for c in recognized]))
    elif contracted:
        tests.append(_status("Recognized vs contracted", "REQUIRES VERIFICATION",
                             "Contracted or booked value is presented; recognized revenue is not separated from it.", [f.slide for f in contracted]))
    else:
        tests.append(_status("Recognized vs contracted", "NOT DISCLOSED", "The deck does not state whether figures are recognized or contracted."))

    basis_claims = [c for c in claims if c.category in {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS} and c.metric in {"arr", "mrr", "revenue"}]
    if basis_claims and all(not any("basis" in a.lower() or "treated as" in a.lower() for a in c.assumptions) for c in basis_claims):
        tests.append(_status("Recurring vs one-time", "DISCLOSED", "Revenue is described as " + ", ".join(sorted({c.category_label.lower() for c in basis_claims})) + ".",
                             [c.slide for c in basis_claims]))
    elif basis_claims:
        tests.append(_status("Recurring vs one-time", "REQUIRES VERIFICATION", "Basis inferred from the deck's business model, not stated for the figure.",
                             [c.slide for c in basis_claims]))
    else:
        tests.append(_status("Recurring vs one-time", "NOT DISCLOSED", "No revenue figure states whether it is recurring or one-time."))

    if customers.paying_customer_count is not None:
        status = "REQUIRES VERIFICATION" if "assumed" in customers.paying_customer_basis or "minimum" in customers.paying_customer_basis else "DISCLOSED"
        tests.append(_status("Paying customer count", status, f"{customers.paying_customer_count} ({customers.paying_customer_basis})"))
    else:
        tests.append(_status("Paying customer count", "NOT DISCLOSED", "No count of paying customers."))

    stated_acv = [m for m in supporting if m.key == "pricing" and re.search(r"\b(?:ACV|average\s+(?:annual\s+|yearly\s+)?(?:contract|deal|order|revenue)|ARPA|ARPU|ASP)\b", m.excerpt, re.I)]
    if stated_acv:
        tests.append(_status("Average contract / customer value", "DISCLOSED", stated_acv[0].excerpt[:120], [m.slide for m in stated_acv]))
    elif evidence.implied_acv != NOT_DISCLOSED:
        tests.append(_status("Average contract / customer value", "REQUIRES VERIFICATION", evidence.implied_acv))
    else:
        tests.append(_status("Average contract / customer value", "NOT DISCLOSED", "Neither stated nor calculable from deck figures."))

    pilot_revenue = [f for f in evidence.figures if f.kind == "pilot_revenue"]
    pilots_exist = any(c.category in {C.PAID_PILOT, C.UNPAID_PILOT} for c in claims)
    if pilot_revenue and rev_figures:
        tests.append(_status("Paid pilot vs production revenue", "DISCLOSED", "Pilot revenue and production revenue are reported separately.",
                             [f.slide for f in pilot_revenue + rev_figures]))
    elif pilots_exist and rev_figures:
        tests.append(_status("Paid pilot vs production revenue", "REQUIRES VERIFICATION",
                             "Pilots are referenced but revenue is not split between pilot fees and production contracts.",
                             [c.slide for c in claims if c.category in {C.PAID_PILOT, C.UNPAID_PILOT}]))
    elif pilot_revenue:
        tests.append(_status("Paid pilot vs production revenue", "REQUIRES VERIFICATION", "Only pilot revenue is reported.", [f.slide for f in pilot_revenue]))
    else:
        tests.append(_status("Paid pilot vs production revenue", "NOT DISCLOSED", "The deck does not state how much revenue, if any, comes from pilots."))

    if customers.concentration != NOT_DISCLOSED:
        tests.append(_status("Customer concentration", "DISCLOSED", customers.concentration, customers.concentration_slides))
    else:
        tests.append(_status("Customer concentration", "NOT DISCLOSED", "Revenue share of the largest customers is not stated."))

    def by_metric(*metrics: str) -> list[TractionClaim]:
        return [c for c in claims if c.metric in metrics and c.evidence_level == 5]

    for attribute, metrics, detail_missing in (("Repeat purchases", ("repeat",), "No repeat-purchase data."),
                                               ("Renewals / retention", ("revenue_retention",), "No renewal, NRR/GRR or logo retention data."),
                                               ("Expansion", ("expansion",), "No expansion or upsell data."),
                                               ("Churn", ("churn",), "No churn data.")):
        found = by_metric(*metrics)
        if attribute == "Expansion" and not found:
            found = [c for c in by_metric("revenue_retention") if re.search(r"\bNRR|NDR|net\s+(?:revenue|dollar)", c.claim, re.I)]
        if attribute == "Churn" and not found:
            found = [c for c in by_metric("revenue_retention") if re.search(r"\bGRR|gross\s+(?:revenue|dollar)|logo\s+retention", c.claim, re.I)]
        if found:
            tests.append(_status(attribute, "DISCLOSED", "; ".join(f"{c.value_text or c.claim[:40]} (S{c.slide})" for c in found[:2]), [c.slide for c in found]))
        else:
            tests.append(_status(attribute, "NOT DISCLOSED", detail_missing))

    base, base_slides = has_growth_base(claims, evidence.figures, series)
    growth_no_base = [c for c in claims if c.metric == "growth" and c.category == C.REVENUE_UNSUPPORTED]
    if base:
        tests.append(_status("Growth rate", "DISCLOSED", "Revenue is reported for at least two periods, so growth can be computed.", base_slides))
    elif growth_no_base:
        tests.append(_status("Growth rate", "REQUIRES VERIFICATION", "A growth rate is claimed without starting and ending values.", [c.slide for c in growth_no_base]))
    else:
        tests.append(_status("Growth rate", "NOT DISCLOSED", "Revenue is not reported for more than one period."))

    recon = [r for r in evidence.reconciliations if r.implied != NOT_DISCLOSED]
    if any(r.status == IssueStatus.RED_FLAG for r in evidence.reconciliations):
        bad = next(r for r in evidence.reconciliations if r.status == IssueStatus.RED_FLAG)
        tests.append(_status("ARR/MRR consistency", "REQUIRES VERIFICATION", f"Does not reconcile: {bad.description}; implied {bad.implied}.", bad.slides))
    elif recon and all(r.status == IssueStatus.CLEAR for r in recon):
        tests.append(_status("ARR/MRR consistency", "DISCLOSED", "Reconciles: " + "; ".join(r.description for r in recon), [s for r in recon for s in r.slides]))
    elif recurring_claim:
        detail = ("Partially reconciles: " + recon[0].description) if recon else \
            ("Cannot be tested: " + ("no pricing that converts to an annual customer value." if count else "no customer count or pricing disclosed."))
        tests.append(_status("ARR/MRR consistency", "REQUIRES VERIFICATION", detail, [recurring_claim.slide]))
    evidence.quality_tests = tests
    return evidence
