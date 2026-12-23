"""Cross-slide consistency checks and claim confidence.

Each issue is RED FLAG (materially misleading or contradictory), VERIFY (plausible but insufficiently
supported) or CLEAR (reasonably supported by deck evidence), with slides, claim ids and a diligence question.
"""

from __future__ import annotations

import re
from datetime import date
from itertools import combinations

from traction_validation.analysis import lexicon as lx
from traction_validation.analysis.claims import ClaimExtraction, forecast_split, is_context_only
from traction_validation.analysis.describe import claim_brief
from traction_validation.analysis.numbers import CUMULATIVE_RE, find_count, find_money, find_percents, fmt_count, fmt_money
from traction_validation.config import Thresholds
from traction_validation.models.schemas import (ClaimCategory, Confidence, ConsistencyIssue, CustomerEvidence, EvidenceItem, IssueStatus,
                                                NOT_DISCLOSED, RevenueEvidence, TractionClaim)
from traction_validation.utils.text import excerpt_of, join_names, slide_ref

C = ClaimCategory
PAYING = {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}
GROWTH_WORD_RE = re.compile(r"\b(?:growth|grew|increase\w*|up|YoY|MoM|QoQ|year[- ]over[- ]year|month[- ]over[- ]month)\b", re.I)
OVERSTATEMENT_CHECKS = {"Pipeline presented as revenue", "Pilots presented as customers", "LOIs presented as contracts",
                        "Forecast blended with historical", "ARR reconciliation", "MRR/ARR reconciliation", "Contradictory revenue status",
                        "Counterparty relationship conflict"}


class _Issues:
    def __init__(self) -> None:
        self.items: list[ConsistencyIssue] = []

    def add(self, status: IssueStatus, check: str, title: str, detail: str, claims: list[TractionClaim] | None = None,
            slides: list[int] | None = None, question: str | None = None) -> None:
        claims = claims or []
        slide_list = sorted(set((slides or []) + [c.slide for c in claims]))
        evidence = [EvidenceItem(slide=c.slide, excerpt=excerpt_of(c.claim, 160), relation="contradicts" if status == IssueStatus.RED_FLAG else "context")
                    for c in claims[:4]]
        self.items.append(ConsistencyIssue(id="", status=status, check=check, title=title, detail=detail, slides=slide_list,
                                           claim_ids=[c.id for c in claims], evidence=evidence, question=question))


def _period_key(claim: TractionClaim, today: date) -> str:
    if claim.time_period == NOT_DISCLOSED or "slide-level" in claim.time_period:
        return "current" if claim.metric in {"arr", "mrr"} else "undated"
    years = re.findall(r"(?:19|20)\d{2}", claim.time_period)
    quarter = re.search(r"\b(Q[1-4]|H[12])\b", claim.time_period, re.I)
    if claim.metric in {"arr", "mrr"} and claim.period_basis in {"point_in_time", "run_rate"}:
        return "current" if years and int(years[-1]) >= today.year - 0 else (years[-1] if years else "current")
    return ((quarter.group(1).upper() + " ") if quarter else "") + (years[-1] if years else claim.time_period.lower())


HISTORICAL_RE = re.compile(r"\b(?:up\s+from|from\s+\$|last\s+year|prior\s+year|previous\s+year|a\s+year\s+(?:ago|earlier)|year[- ]ago|previously"
                           r"|was\s+\$|at\s+(?:the\s+)?(?:start|end)\s+of\s+last)\b", re.I)


def _explicitly_dated(claim: TractionClaim) -> bool:
    return claim.time_period != NOT_DISCLOSED and "slide-level" not in claim.time_period


def _comparable_figure(claim: TractionClaim, today: date) -> bool:
    """A revenue figure that describes the company's own actual revenue (not a market estimate, target or prior-period base)."""
    if is_context_only(claim.claim, claim.slide_title):
        return False
    current, forward = forecast_split(claim.claim, claim.slide_title, today)
    if current is None:
        return False
    money = find_money(claim.claim)
    if HISTORICAL_RE.search(claim.claim) and len(money) == 1:
        return False  # "up from $290K last year" on its own is the prior-period base, not a second current figure
    return True


def _check_revenue_figures(claims: list[TractionClaim], issues: _Issues, thresholds: Thresholds, today: date) -> None:
    figures = [c for c in claims if c.metric in {"arr", "mrr", "revenue"} and c.money_value
               and c.category not in {C.LOI_MOU, C.QUALIFIED_PIPELINE, C.UNQUALIFIED_PIPELINE, C.SIGNED_CONTRACT}
               and _comparable_figure(c, today)]
    groups: dict[tuple[str, str], list[TractionClaim]] = {}
    for claim in figures:
        groups.setdefault((claim.metric, _period_key(claim, today)), []).append(claim)
    flagged = False
    for (metric, period), group in groups.items():
        if metric == "revenue" and period == "undated":
            continue
        # Compare every figure with the period's anchor (dated, most material) rather than every pair: one mismatching figure is
        # one issue, not one per other figure.
        anchor = max(group, key=lambda c: (_explicitly_dated(c), c.materiality, -c.slide))
        reported: set[float] = set()
        for other in group:
            if other is anchor or (other.slide == anchor.slide and other.claim == anchor.claim) or other.money_value in reported:
                continue
            a, b = sorted([anchor, other], key=lambda c: c.slide)
            diff = abs(a.money_value - b.money_value) / max(a.money_value, b.money_value)  # type: ignore[operator]
            if diff <= thresholds.figure_mismatch:
                continue
            reported.add(other.money_value)  # type: ignore[arg-type]
            label = metric.upper() if metric != "revenue" else f"revenue ({period})"
            same_basis = _explicitly_dated(a) == _explicitly_dated(b)  # both dated, or both presented as current without a date
            status = IssueStatus.RED_FLAG if diff > 0.15 and same_basis else IssueStatus.VERIFY
            reason = ("." if status == IssueStatus.RED_FLAG else
                      "; this may be rounding or a timing difference." if diff <= 0.15 else
                      "; only one figure is dated, so they may refer to different periods.")
            issues.add(status, "Different revenue figures", f"{label} stated as {a.value_text} (S{a.slide}) and {b.value_text} (S{b.slide})",
                       f"The deck gives two {label} figures {diff:.0%} apart for the same period" + reason,
                       [a, b], question=(f"Please reconcile the {a.value_text} {label} on slide {a.slide} with the {b.value_text} on slide "
                                         f"{b.slide}: which is current, what period does each cover, and how is each calculated?"))
            flagged = True
    repeated = [g for g in groups.values() if len({c.slide for c in g}) >= 2]
    if repeated and not flagged:
        g = repeated[0]
        issues.add(IssueStatus.CLEAR, "Different revenue figures", f"{g[0].metric_label} consistent across {slide_ref([c.slide for c in g])}",
                   f"{g[0].value_text} is reported consistently on {len({c.slide for c in g})} slides.", g)


def _qualifier(claim: TractionClaim) -> str:
    match = re.search(r"\d[\d,.]*\s?[km]?\+?\s+((?:[a-z-]+\s+){0,2})(?:customers?|clients?|accounts)", claim.claim, re.I)
    words = (match.group(1) if match else "").lower().split()
    return " ".join(w for w in words if w not in {"total", "active", "current"})


def _check_customer_counts(claims: list[TractionClaim], issues: _Issues, today: date) -> None:
    counts = [c for c in claims if c.metric in {"customers", "paying_customers"} and c.count_value and c.unit == "count"
              and not (c.value_text or "").endswith("named") and c.category not in {C.UNPAID_PILOT, C.PAID_PILOT, C.LOI_MOU}]
    flagged = False
    for a, b in combinations(counts, 2):
        if a.count_value == b.count_value or a.slide == b.slide:
            continue
        pa, pb = _period_key(a, today), _period_key(b, today)
        if pa != pb and "undated" not in (pa, pb):
            continue
        qa, qb = _qualifier(a), _qualifier(b)
        if qa != qb and not ({qa, qb} <= {"", "paying", "paid"}):
            continue
        diff = abs(a.count_value - b.count_value) / max(a.count_value, b.count_value)  # type: ignore[operator]
        if diff <= 0.10:
            continue
        status = IssueStatus.RED_FLAG if qa == qb else IssueStatus.VERIFY
        issues.add(status, "Inconsistent customer counts", f"Customer count {fmt_count(a.count_value)} (S{a.slide}) vs {fmt_count(b.count_value)} (S{b.slide})",
                   "Two customer counts for the same (or an unstated) period do not agree"
                   + (", and one is described as paying while the other is not." if qa != qb else "."), [a, b],
                   question=(f"Slides {a.slide} and {b.slide} give different customer counts ({fmt_count(a.count_value)} vs {fmt_count(b.count_value)}); "
                             "how many customers are paying today, and how is a customer defined?"))
        flagged = True
    if not flagged and len({c.slide for c in counts}) >= 2 and len({c.count_value for c in counts}) == 1:
        issues.add(IssueStatus.CLEAR, "Inconsistent customer counts", "Customer count consistent across slides",
                   f"{fmt_count(counts[0].count_value)} customers reported consistently.", counts)


def _check_reconciliations(revenue: RevenueEvidence, claims: list[TractionClaim], issues: _Issues) -> None:
    for rec in revenue.reconciliations:
        check = "MRR/ARR reconciliation" if "MRR" in rec.description and "×" in rec.description and "customers" not in rec.description else "ARR reconciliation"
        related = [c for c in claims if c.slide in rec.slides and (c.metric in {"arr", "mrr", "customers", "paying_customers"})]
        if rec.status == IssueStatus.CLEAR:
            issues.add(IssueStatus.CLEAR, check, "Recurring revenue reconciles with customers and pricing" if check == "ARR reconciliation"
                       else "ARR reconciles with MRR × 12", f"{rec.description}: claimed {rec.claimed}, implied {rec.implied}.", related, rec.slides)
            continue
        if rec.implied == "NOT DISCLOSED":
            issues.add(IssueStatus.VERIFY, check, "ARR cannot be rebuilt from per-unit pricing", f"{rec.description}. {rec.assumptions[0]}.", related, rec.slides,
                       question=f"Please provide seat/unit counts and price per customer to reconcile the {rec.claimed} recurring revenue (slides {', '.join(map(str, rec.slides))}).")
            continue
        direction = "exceeds" if (rec.ratio or 1) > 1 else "falls short of"
        issues.add(rec.status, check, f"{rec.claimed} claimed {direction} the {rec.implied} implied by deck figures",
                   f"{rec.description}: the claimed figure is {rec.ratio:.1f}× the implied value. Assumptions: {'; '.join(rec.assumptions[:2])}.",
                   related, rec.slides,
                   question=(f"Please reconcile the {rec.claimed} on slide {rec.slides[0]} with the customer count and pricing on slide(s) "
                             f"{', '.join(map(str, rec.slides[1:])) or rec.slides[0]} (implied {rec.implied}); provide a customer-level revenue schedule."))


def _check_misclassification(claims: list[TractionClaim], issues: _Issues) -> None:
    pipeline_rev = [c for c in claims if c.category in {C.QUALIFIED_PIPELINE, C.UNQUALIFIED_PIPELINE}
                    and (c.metric in {"arr", "mrr", "revenue", "bookings"} or c.misleading_terminology)]
    for c in pipeline_rev:
        issues.add(IssueStatus.RED_FLAG, "Pipeline presented as revenue", f"Pipeline described as revenue on slide {c.slide}",
                   f"'{excerpt_of(c.claim, 110)}' uses revenue terms for pipeline or potential value.", [c],
                   question=f"The {c.value_text or 'figure'} on slide {c.slide} is described as revenue but refers to pipeline or potential value; how much of it is signed and invoiced today?")
    pilots_as_customers = [c for c in claims if c.category in {C.UNPAID_PILOT, C.PAID_PILOT} and c.misleading_terminology
                           and (c.metric in {"customers", "paying_customers", "logos", "arr", "mrr"} or re.search(r"\b(?:customers?|clients?)\b", c.claim, re.I))]
    for c in pilots_as_customers:
        issues.add(IssueStatus.RED_FLAG, "Pilots presented as customers", f"Pilot participants counted as customers (S{c.slide})",
                   f"'{excerpt_of(c.claim, 110)}' presents pilot relationships as customers or recurring revenue.", [c],
                   question=f"Of the customers referenced on slide {c.slide}, which are in paid or unpaid pilots, and which have signed production contracts?")
    lois_as_contracts = [c for c in claims if c.category == C.LOI_MOU and c.misleading_terminology]
    for c in lois_as_contracts:
        issues.add(IssueStatus.RED_FLAG, "LOIs presented as contracts", f"LOIs described as contracts, customers or revenue (S{c.slide})",
                   f"'{excerpt_of(c.claim, 110)}' attaches contract, customer or revenue language to LOIs/MOUs.", [c],
                   question=f"Are the LOIs/MOUs on slide {c.slide} binding? Please share them, with any executed contracts they have converted into.")


def _check_counterparties(customers: CustomerEvidence, claims: list[TractionClaim], issues: _Issues) -> None:
    conflicts = [n for n in customers.named_counterparties if n.conflicting]
    if not conflicts:
        return
    weaker = sorted({r for n in conflicts for r in n.relationships if r not in {"paying customer", "customer (relationship not stated)"}})
    related = [c for c in claims if any(n.name in c.counterparties for n in conflicts)]
    names = join_names([n.name for n in conflicts])
    issues.add(IssueStatus.RED_FLAG, "Counterparty relationship conflict",
               f"{names} presented as customers but elsewhere as {', '.join(weaker) or 'a weaker relationship'}",
               "; ".join(f"{n.name}: {', '.join(n.relationships)} ({slide_ref(n.slides)})" for n in conflicts[:3]) + ".", related,
               question=(f"{conflicts[0].name} appears as a customer on one slide and as a {weaker[0] if weaker else 'prospect'} on another "
                         f"(slides {', '.join(map(str, conflicts[0].slides))}); what is the actual commercial relationship and has it produced revenue?"))


def _check_logos(claims: list[TractionClaim], customers: CustomerEvidence, issues: _Issues) -> None:
    conflicted_names = {n.name for n in customers.named_counterparties if n.conflicting}
    for c in claims:
        if c.metric in {"logos", "working_with", "customers"} and c.category == C.OTHER and c.evidence_level == 0 \
                and (c.counterparties or c.metric == "logos") and not (set(c.counterparties) & conflicted_names):
            subject = (f"{len(c.counterparties)} named organizations" if c.counterparties else
                       "organizations described as 'working with'" if c.metric == "working_with" else "customer logos")
            issues.add(IssueStatus.VERIFY, "Customer logos without relationship", f"{subject.capitalize()} without a stated relationship (S{c.slide})",
                       f"Slide {c.slide} presents {subject}{' (' + join_names(c.counterparties) + ')' if c.counterparties else ''} without saying "
                       "whether they pay, are piloting, signed LOIs or are prospects.", [c],
                       question=(f"Of the {subject} shown on slide {c.slide}, how many have paid the company, how many are in pilots, and "
                                 "how many are represented only by LOIs or discussions? Please provide a customer revenue list."))


def _check_cumulative(claims: list[TractionClaim], issues: _Issues) -> None:
    has_active = any(c.metric == "active_users" for c in claims)
    cumulative_users = [c for c in claims if c.category == C.USERS and c.metric in {"users", "downloads"} and c.value is not None]
    if cumulative_users and not has_active:
        ambiguous = [c for c in cumulative_users if not CUMULATIVE_RE.search(c.claim) and not re.search(r"registered|sign[- ]?ups?|downloads?|installs?", c.claim, re.I)]
        c = cumulative_users[0]
        issues.add(IssueStatus.VERIFY, "Cumulative metrics presented as current",
                   f"{claim_brief(c, with_slide=False)} with no active-user figure" + (" (active vs cumulative not stated)" if ambiguous else ""),
                   "User, download or registration totals are shown without monthly active users or retention, so current usage is unknown.",
                   cumulative_users[:3],
                   question=f"The {c.value_text} {c.metric_label.lower()} on slide {c.slide} appear cumulative; how many were active in the last 30 days, and what is 90-day retention?")
    cumulative_revenue = [c for c in claims if c.metric in {"revenue", "customers", "paying_customers"} and c.period_basis == "cumulative"
                          and c.value is not None]
    for c in cumulative_revenue[:2]:
        issues.add(IssueStatus.VERIFY, "Cumulative metrics presented as current", f"Cumulative {c.metric_label.lower()} figure (S{c.slide})",
                   f"'{excerpt_of(c.claim, 100)}' is cumulative; the current run-rate or active count is NOT DISCLOSED.", [c],
                   question=f"What is the current (last 12 months or run-rate) figure behind the cumulative {c.value_text or c.metric_label.lower()} on slide {c.slide}?")


def _check_gross(claims: list[TractionClaim], extraction: ClaimExtraction, issues: _Issues) -> None:
    take_rate = any(re.search(r"take\s+rate|commission|net\s+revenue", m.excerpt, re.I) for m in extraction.supporting)
    for c in claims:
        if c.metric != "gmv":
            continue
        if c.misleading_terminology:
            issues.add(IssueStatus.RED_FLAG, "Gross metrics without net economics", f"GMV described as revenue (S{c.slide})",
                       f"'{excerpt_of(c.claim, 100)}' presents gross volume in revenue terms.", [c],
                       question=f"What take rate and net revenue correspond to the {c.value_text} on slide {c.slide}?")
        elif not take_rate:
            issues.add(IssueStatus.VERIFY, "Gross metrics without net economics", f"{c.value_text or 'GMV'} gross volume without take rate (S{c.slide})",
                       "Gross volume is shown without take rate, net revenue or contribution margin.", [c],
                       question=f"What take rate, net revenue and contribution margin correspond to the {c.value_text or 'gross volume'} on slide {c.slide}?")


def _check_growth(claims: list[TractionClaim], revenue: RevenueEvidence, issues: _Issues) -> None:
    base_disclosed = any(t.attribute == "Growth rate" and t.status == "DISCLOSED" for t in revenue.quality_tests)
    for c in claims:
        pct = find_percents(c.claim)
        if not pct or not GROWTH_WORD_RE.search(c.claim):
            continue
        has_base = len(find_money(c.claim)) >= 2 or bool(re.search(r"\bfrom\b.{0,30}\bto\b", c.claim, re.I))
        if has_base or (base_disclosed and c.metric in {"arr", "mrr", "revenue"}):
            continue
        if c.metric in {"revenue_retention", "churn", "concentration", "conversion_rate", "repeat"}:
            continue
        issues.add(IssueStatus.VERIFY, "Growth without starting values", f"{pct[0].text.replace(' ', '')} growth without a base (S{c.slide})",
                   f"'{excerpt_of(c.claim, 100)}' gives a growth rate without the starting value or period.", [c],
                   question=f"What starting and ending values and periods underlie the {pct[0].text.replace(' ', '')} growth on slide {c.slide}?")


def _check_undated(claims: list[TractionClaim], issues: _Issues) -> None:
    undated = [c for c in claims if c.time_period == NOT_DISCLOSED and c.value is not None and c.evidence_level >= 1 and c.materiality >= 6
               and c.metric not in {"growth", "grants_awards"}]
    if undated:
        issues.add(IssueStatus.VERIFY, "Undated traction claims", f"{len(undated)} material figure(s) without a date ({slide_ref([c.slide for c in undated])})",
                   "Undated: " + "; ".join(claim_brief(c) for c in undated[:4]) + ". Without dates, figures cannot be placed in time or compared.", undated,
                   question=f"As of what date is each traction figure on {slide_ref([c.slide for c in undated]).replace('S', 'slide ')} measured?")
    elif any(c.value is not None and c.materiality >= 6 for c in claims):
        issues.add(IssueStatus.CLEAR, "Undated traction claims", "Material traction figures are dated", "Every material quantified claim has a period or date.")


def _check_forecast_blending(claims: list[TractionClaim], extraction: ClaimExtraction, issues: _Issues) -> None:
    labeled_slides: set[int] = set()
    for series in extraction.time_series:
        actual = [p for p in series.points if not p.is_forecast]
        forecast = [p for p in series.points if p.is_forecast]
        if not actual or not forecast:
            continue
        related = [c for c in claims if c.slide == series.slide]
        if series.labeled_forecast:
            # Projections in their own, labeled columns are not presented as traction; only unlabeled future periods are a problem.
            if series.slide not in labeled_slides:
                labeled_slides.add(series.slide)
                issues.add(IssueStatus.CLEAR, "Forecast blended with historical", f"Projections labeled separately from actuals (S{series.slide})",
                           f"'{series.label}' shows {len(actual)} actual and {len(forecast)} projected periods "
                           f"({', '.join(p.period for p in forecast[:3])}); the projected periods are labeled and are not scored as traction.",
                           related, [series.slide])
        else:
            issues.add(IssueStatus.RED_FLAG, "Forecast blended with historical", f"Future periods shown as if actual (S{series.slide})",
                       f"'{series.label}' includes future periods ({', '.join(p.period for p in forecast[:3])}) without a projection label.",
                       related, [series.slide],
                       question=f"In the '{series.label}' series on slide {series.slide}, which figures are actual (from management accounts) and which are projections?")
    by_slide: dict[int, list] = {}
    for f in extraction.forecasts:
        by_slide.setdefault(f.slide, []).append(f)
    for slide, forecasts in by_slide.items():
        if any(s.slide == slide for s in extraction.time_series):
            continue
        historical = [c for c in claims if c.slide == slide and c.metric in {"arr", "mrr", "revenue"} and c.evidence_level == 5]
        revenue_forecasts = [f for f in forecasts if f.metric in {"arr", "mrr", "revenue"} and f.value_text]
        if historical and revenue_forecasts:
            unlabeled = [f for f in revenue_forecasts if not lx.FORECAST_RE.search(f.excerpt) and not re.search(r"(?:19|20)\d{2}\s?[EFP]\b", f.excerpt)]
            status = IssueStatus.RED_FLAG if unlabeled else IssueStatus.VERIFY
            issues.add(status, "Forecast blended with historical", f"Historical and forecast revenue on the same slide (S{slide})",
                       f"Slide {slide} reports {claim_brief(historical[0], with_slide=False)} next to forward-looking figures"
                       + (" that are not labeled as projections." if unlabeled else " (labeled as projections)."), historical, [slide],
                       question=f"On slide {slide}, which revenue figures are actual and which are projections, and what are the forecast assumptions?")


def _check_pre_revenue(claims: list[TractionClaim], extraction: ClaimExtraction, issues: _Issues) -> None:
    if not extraction.pre_revenue_slides:
        return
    revenue = [c for c in claims if c.metric in {"arr", "mrr", "revenue"} and c.category in PAYING]
    if revenue:
        issues.add(IssueStatus.RED_FLAG, "Contradictory revenue status", "Deck says pre-revenue but also reports revenue",
                   f"Slide {extraction.pre_revenue_slides[0]} describes the company as pre-revenue, while {claim_brief(revenue[0])} is reported.",
                   revenue, extraction.pre_revenue_slides,
                   question=f"Slide {extraction.pre_revenue_slides[0]} says pre-revenue but slide {revenue[0].slide} reports revenue; which is correct, and what has been invoiced to date?")


def run_consistency_checks(claims: list[TractionClaim], extraction: ClaimExtraction, customers: CustomerEvidence, revenue: RevenueEvidence,
                           thresholds: Thresholds, today: date) -> list[ConsistencyIssue]:
    issues = _Issues()
    _check_pre_revenue(claims, extraction, issues)
    _check_misclassification(claims, issues)
    _check_counterparties(customers, claims, issues)
    _check_reconciliations(revenue, claims, issues)
    _check_revenue_figures(claims, issues, thresholds, today)
    _check_customer_counts(claims, issues, today)
    _check_forecast_blending(claims, extraction, issues)
    _check_gross(claims, extraction, issues)
    _check_logos(claims, customers, issues)
    _check_cumulative(claims, issues)
    _check_growth(claims, revenue, issues)
    _check_undated(claims, issues)
    order = {IssueStatus.RED_FLAG: 0, IssueStatus.VERIFY: 1, IssueStatus.CLEAR: 2}
    by_id = {c.id: c for c in claims}
    items = sorted(issues.items, key=lambda i: (order[i.status], -max((by_id[c].materiality for c in i.claim_ids if c in by_id), default=0)))
    for number, issue in enumerate(items, start=1):
        issue.id = f"I{number:02d}"
    return items


def assign_confidence(claims: list[TractionClaim], issues: list[ConsistencyIssue]) -> None:
    """High / Medium / Low confidence from quantification, dating, corroboration and consistency results."""
    red_ids = {cid for i in issues if i.status == IssueStatus.RED_FLAG for cid in i.claim_ids}
    clear_ids = {cid for i in issues if i.status == IssueStatus.CLEAR for cid in i.claim_ids}
    for a, b in combinations(claims, 2):
        if a.slide != b.slide and a.metric == b.metric and a.value is not None and b.value is not None and a.unit == b.unit \
                and abs(a.value - b.value) <= 0.05 * max(abs(a.value), abs(b.value), 1):
            a.supporting_evidence.append(EvidenceItem(slide=b.slide, excerpt=excerpt_of(b.claim, 160), relation="corroborates"))
            b.supporting_evidence.append(EvidenceItem(slide=a.slide, excerpt=excerpt_of(a.claim, 160), relation="corroborates"))
            if b.slide not in a.slides:
                a.slides.append(b.slide)
            if a.slide not in b.slides:
                b.slides.append(a.slide)
    for claim in claims:
        if claim.id in clear_ids and not any(e.relation == "corroborates" for e in claim.supporting_evidence):
            claim.supporting_evidence.append(EvidenceItem(slide=claim.slide, excerpt="Reconciles with other deck figures (see consistency checks).",
                                                          relation="corroborates"))
        quantified = claim.value is not None
        dated = claim.time_period != NOT_DISCLOSED and "slide-level" not in claim.time_period
        corroborated = any(e.relation == "corroborates" for e in claim.supporting_evidence) or bool(claim.counterparties)
        points = int(quantified) + int(dated) + int(corroborated)
        confidence = Confidence.HIGH if points == 3 and not claim.assumptions else Confidence.MEDIUM if points >= 2 else Confidence.LOW
        if claim.evidence_level == 0 or claim.misleading_terminology or claim.id in red_ids:
            confidence = Confidence.LOW
        elif claim.in_notes and confidence == Confidence.HIGH:
            confidence = Confidence.MEDIUM
        claim.confidence = confidence
