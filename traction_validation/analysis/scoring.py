"""Traction Credibility Score (0–100) and Commercial Traction Stage.

Paying Demand 25 · Revenue Quality 20 · Customer Validation 15 · Retention / Repeat 10 · Growth Evidence 10 ·
Evidence Quality 10 · Claim Consistency 10. Missing information earns nothing.
"""

from __future__ import annotations

import re

from traction_validation.analysis.describe import claim_brief, join_briefs
from traction_validation.analysis.numbers import find_percents, fmt_money
from traction_validation.analysis.revenue import has_growth_base
from traction_validation.extractors.base import DeckDocument
from traction_validation.models.schemas import (ClaimCategory, CommercialStage, Confidence, ConsistencyIssue, CustomerEvidence, IssueStatus,
                                                NOT_DISCLOSED, RevenueEvidence, ScoreComponent, TimeSeries, TractionClaim, TractionScore)

C = ClaimCategory
PAYING = {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}
# (key, name, maximum) in report order. The structural template and tests read this list.
COMPONENTS = [("paying_demand", "Paying Demand", 25), ("revenue_quality", "Revenue Quality", 20),
              ("customer_validation", "Customer Validation", 15), ("retention", "Retention / Repeat Behavior", 10),
              ("growth", "Growth Evidence", 10), ("evidence_quality", "Evidence Quality", 10), ("consistency", "Claim Consistency", 10)]


def _clamp(value: float, maximum: int) -> int:
    return int(max(0, min(maximum, round(value))))


def material_claims(claims: list[TractionClaim]) -> list[TractionClaim]:
    material = [c for c in claims if c.materiality >= 6 or (c.evidence_level >= 2 and c.value is not None)]
    return material or claims


def _paying_demand(claims: list[TractionClaim], customers: CustomerEvidence, revenue: RevenueEvidence, issues: list[ConsistencyIssue]) -> ScoreComponent:
    paying = [c for c in claims if c.evidence_level == 5 and c.paying_demand == "YES"]
    evidence: list[str] = []
    if paying:
        strong = any(c.confidence in (Confidence.HIGH, Confidence.MEDIUM) for c in paying)
        points = 10.0 if strong else 6.0
        evidence.append("L5 evidence: " + join_briefs(sorted(paying, key=lambda c: -c.materiality)))
        count = customers.paying_customer_count
        if count is not None:
            count_points = 2 if count < 3 else 4 if count < 10 else 6 if count < 50 else 8
            if "assumed" in customers.paying_customer_basis or "minimum" in customers.paying_customer_basis:
                count_points //= 2
            points += count_points
            evidence.append(f"Paying customers: {count} ({customers.paying_customer_basis})")
        annual = revenue.annualized_revenue
        red_recon = any(i.status == IssueStatus.RED_FLAG and i.check in {"ARR reconciliation", "MRR/ARR reconciliation", "Different revenue figures"}
                        for i in issues)
        if annual is not None and not red_recon:
            points += 1 if annual < 50_000 else 3 if annual < 250_000 else 5 if annual < 1_000_000 else 7
            evidence.append(f"Annualized revenue {fmt_money(annual)} ({revenue.annualized_basis})")
        elif red_recon:
            points -= 3
            evidence.append("Revenue magnitude not credited: figures do not reconcile")
        reasoning = (f"Paying demand is evidenced ({'with at least one dated or corroborated claim' if strong else 'but only at low confidence'}); "
                     f"points reflect {'customer count and ' if count is not None else ''}revenue magnitude where reconcilable.")
        return ScoreComponent(key="paying_demand", name="Paying Demand", score=_clamp(points, 25), max_score=25, evidence=evidence, reasoning=reasoning)
    level4 = [c for c in claims if c.evidence_level == 4]
    level3 = [c for c in claims if c.evidence_level == 3]
    level2 = [c for c in claims if c.evidence_level == 2]
    if level4:
        points = 5 + min(3, len(level4)) + (1 if any(c.paying_demand == "YES" for c in level4) else 0)
        evidence.append("L4 evidence only: " + join_briefs(level4))
        reasoning = "No recurring or recognized revenue is evidenced; paid pilots, orders or signed contracts earn partial credit."
    elif level3:
        points = 3
        evidence.append("L3 evidence only: " + join_briefs(level3))
        reasoning = "Only unpaid pilots, trials or usage are evidenced; no payment."
    elif level2:
        points = 1
        evidence.append("L2 evidence only: " + join_briefs(level2))
        reasoning = "Only intent (LOIs, partnerships, qualified pipeline) is evidenced; no payment."
    else:
        points = 0
        reasoning = "No paying customers, revenue or commercial commitments are evidenced."
    return ScoreComponent(key="paying_demand", name="Paying Demand", score=_clamp(points, 25), max_score=25, evidence=evidence, reasoning=reasoning)


def _revenue_quality(revenue: RevenueEvidence, issues: list[ConsistencyIssue]) -> ScoreComponent:
    if not revenue.revenue_claimed:
        return ScoreComponent(key="revenue_quality", name="Revenue Quality", score=0, max_score=20,
                              evidence=["No revenue figures in the deck"], reasoning="Nothing to assess; missing revenue information earns no points.")
    disclosed = [t for t in revenue.quality_tests if t.status == "DISCLOSED"]
    partial = [t for t in revenue.quality_tests if t.status == "REQUIRES VERIFICATION"]
    points = len(disclosed) * 1.8 + len(partial) * 0.5
    red_recon = [i for i in issues if i.status == IssueStatus.RED_FLAG and i.check in {"ARR reconciliation", "MRR/ARR reconciliation"}]
    red_figures = [i for i in issues if i.status == IssueStatus.RED_FLAG and i.check in {"Different revenue figures", "Contradictory revenue status"}]
    points -= 6 * len(red_recon) + 4 * len(red_figures)
    missing = [t.attribute for t in revenue.quality_tests if t.status == "NOT DISCLOSED"]
    evidence = [f"Disclosed: {', '.join(t.attribute for t in disclosed) or 'none'}"]
    if partial:
        evidence.append(f"Requires verification: {', '.join(t.attribute for t in partial)}")
    if missing:
        evidence.append(f"Not disclosed: {', '.join(missing)}")
    reasoning = (f"{len(disclosed)} of {len(revenue.quality_tests)} revenue-quality attributes are disclosed"
                 + (f"; {len(red_recon) + len(red_figures)} reconciliation red flag(s) deducted." if red_recon or red_figures else "."))
    return ScoreComponent(key="revenue_quality", name="Revenue Quality", score=_clamp(points, 20), max_score=20, evidence=evidence, reasoning=reasoning)


def _customer_validation(claims: list[TractionClaim], customers: CustomerEvidence) -> ScoreComponent:
    evidence: list[str] = []
    points = 0.0
    paying_names = {n for c in claims if c.category in PAYING for n in c.counterparties}
    if paying_names:
        points += min(5, 1.5 * len(paying_names))
        evidence.append(f"{len(paying_names)} named paying customer(s)")
    if customers.paying_customer_count and "Stated" in customers.paying_customer_basis:
        points += 3 if customers.paying_customer_count >= 10 else 2
        evidence.append(f"Paying customer count stated: {customers.paying_customer_count}")
    level4 = [c for c in claims if c.evidence_level == 4]
    if level4:
        points += min(4, 2 * len(level4))
        evidence.append("Commitments: " + join_briefs(level4, 2))
    identifiable = [c for c in claims if c.evidence_level == 3 and (c.counterparties or c.count_value)]
    if identifiable:
        points += min(3, 1.5 * len(identifiable))
        evidence.append("Pilots/usage at identifiable organizations: " + join_briefs(identifiable, 2))
    if customers.testimonials:
        points += min(2, len(customers.testimonials))
        evidence.append(f"{len(customers.testimonials)} attributed testimonial(s)")
    named_lois = [c for c in claims if c.category == C.LOI_MOU and c.counterparties]
    if named_lois:
        points += min(2, 0.5 * sum(len(c.counterparties) for c in named_lois))
        evidence.append("Named LOI counterparties")
    conflicts = [n for n in customers.named_counterparties if n.conflicting]
    if conflicts:
        points -= 3 * len(conflicts)
        evidence.append(f"{len(conflicts)} organization(s) presented with conflicting relationships")
    unclear = [c for c in claims if c.metric in {"logos", "working_with"} and c.evidence_level == 0]
    if unclear:
        evidence.append(f"{len(unclear)} logo/name claim(s) without a stated relationship (no credit)")
    reasoning = ("Credit for identifiable customers whose relationship is stated; logos without a relationship earn nothing."
                 if evidence else "No identifiable customer validation in the deck.")
    return ScoreComponent(key="customer_validation", name="Customer Validation", score=_clamp(points, 15), max_score=15, evidence=evidence, reasoning=reasoning)


def _annual_churn(claim: TractionClaim) -> float | None:
    pct = find_percents(claim.claim)
    if not pct:
        return None
    value = pct[0].value / 100
    if re.search(r"\bmonthly|per\s+month|/\s?mo|MoM\b", claim.claim, re.I):
        return 1 - (1 - value) ** 12
    if re.search(r"\bannual|per\s+year|yearly|/\s?yr|YoY\b", claim.claim, re.I):
        return value
    return None


def _retention(claims: list[TractionClaim]) -> ScoreComponent:
    evidence: list[str] = []
    best = 0.0
    extras = 0.0
    for c in claims:
        if c.evidence_level != 5 and not (c.category == C.USAGE and c.metric == "revenue_retention"):
            continue
        pct = find_percents(c.claim)
        value = pct[0].value if pct else None
        if c.metric == "revenue_retention" and c.category in PAYING:
            if re.search(r"\bNRR|NDR|net\s+(?:revenue|dollar)", c.claim, re.I) and value is not None:
                pts = 8 if value >= 110 else 6 if value >= 100 else 4 if value >= 90 else 2
            elif value is not None:
                pts = 6 if value >= 90 else 4 if value >= 80 else 2
            else:
                pts = 3
            best = max(best, pts)
            evidence.append(claim_brief(c))
        elif c.metric == "churn" and c.category in PAYING:
            annual = _annual_churn(c)
            pts = 2 if annual is None else 6 if annual <= 0.10 else 4 if annual <= 0.20 else 2 if annual <= 0.35 else 1
            best = max(best, pts)
            evidence.append(claim_brief(c) + ("" if annual is not None else " (period not stated)"))
        elif c.metric == "repeat":
            pts = (6 if value >= 40 else 4 if value >= 20 else 2) if value is not None else 3
            best = max(best, pts)
            evidence.append(claim_brief(c))
        elif c.metric == "expansion":
            extras += 2
            evidence.append(claim_brief(c))
    if not best:
        usage_retention = [c for c in claims if c.category == C.USAGE and re.search(r"retention|cohort", c.claim, re.I) and c.value is not None]
        if usage_retention:
            best = 3
            evidence.append("User retention only: " + join_briefs(usage_retention, 2))
    points = best + min(2, extras)
    reasoning = ("Scored on the strongest disclosed retention, churn or repeat-purchase metric." if evidence
                 else "No retention, churn, renewal or repeat-purchase data is disclosed.")
    return ScoreComponent(key="retention", name="Retention / Repeat Behavior", score=_clamp(points, 10), max_score=10, evidence=evidence, reasoning=reasoning)


def _growth(claims: list[TractionClaim], revenue: RevenueEvidence, series: list[TimeSeries], issues: list[ConsistencyIssue]) -> ScoreComponent:
    evidence: list[str] = []
    points = 0.0
    base, slides = has_growth_base(claims, revenue.figures, series)
    if base:
        points += 6
        evidence.append(f"Revenue reported for multiple periods (S{', S'.join(map(str, sorted(set(slides))[:3]))})")
        long_series = [s for s in series if len([p for p in s.points if not p.is_forecast]) >= 3 and re.search(r"revenue|ARR|MRR|sales", s.label, re.I)]
        if long_series:
            points += 2
            evidence.append(f"{len(long_series[0].points)}-period series on slide {long_series[0].slide}")
        points += 2
    no_base = [c for c in claims if c.metric == "growth" and c.value is not None]
    if no_base and not base:
        revenue_growth = [c for c in no_base if c.category == C.REVENUE_UNSUPPORTED]
        points += 2 if revenue_growth else 1
        evidence.append("Growth rate without base: " + join_briefs(no_base, 2))
    customer_series = [c for c in claims if c.metric in {"customers", "paying_customers"} and re.search(r"\bfrom\b.{0,30}\bto\b|up\s+from", c.claim, re.I)]
    if customer_series:
        points += 2
        evidence.append("Customer growth with base: " + join_briefs(customer_series, 1))
    blended = [i for i in issues if i.check == "Forecast blended with historical" and i.status == IssueStatus.RED_FLAG]
    if blended:
        points -= 3
        evidence.append("Deduction: forecast figures blended with actuals")
    reasoning = ("Growth credited only where starting and ending values are disclosed; rates without bases earn little."
                 if evidence else "No growth evidence with values over time.")
    return ScoreComponent(key="growth", name="Growth Evidence", score=_clamp(points, 10), max_score=10, evidence=evidence, reasoning=reasoning)


def _evidence_quality(claims: list[TractionClaim], deck: DeckDocument) -> ScoreComponent:
    material = material_claims(claims)
    if not material:
        return ScoreComponent(key="evidence_quality", name="Evidence Quality", score=0, max_score=10, evidence=["No traction claims"],
                              reasoning="No claims to assess.")
    total = 0.0
    for c in material:
        dated = c.time_period != NOT_DISCLOSED and "slide-level" not in c.time_period
        corroborated = bool(c.counterparties) or any(e.relation == "corroborates" for e in c.supporting_evidence) or c.confidence == Confidence.HIGH
        total += 0.35 * dated + 0.35 * (c.value is not None) + 0.3 * corroborated
    quality = total / len(material)
    unsupported = [c for c in material if c.evidence_level == 0]
    points = 10 * quality - min(3, len(unsupported))
    image_share = len(deck.image_only_slides) / max(1, deck.slide_count)
    evidence = [f"{len(material)} material claims: {sum(c.time_period != NOT_DISCLOSED for c in material)} dated, "
                f"{sum(c.value is not None for c in material)} quantified, {len(unsupported)} unsupported (L0)"]
    if image_share > 0.3:
        points -= 1
        evidence.append(f"{len(deck.image_only_slides)} image-only slides could not be read")
    return ScoreComponent(key="evidence_quality", name="Evidence Quality", score=_clamp(points, 10), max_score=10, evidence=evidence,
                          reasoning="Share of material claims that are dated, quantified and corroborated or named, less unsupported claims.")


def _consistency(claims: list[TractionClaim], issues: list[ConsistencyIssue]) -> ScoreComponent:
    material = material_claims(claims)
    if not claims:
        return ScoreComponent(key="consistency", name="Claim Consistency", score=0, max_score=10, evidence=["No claims to cross-check"],
                              reasoning="Consistency cannot be credited without claims.")
    red = [i for i in issues if i.status == IssueStatus.RED_FLAG]
    verify = [i for i in issues if i.status == IssueStatus.VERIFY]
    points = 10 - 4 * len(red) - min(5, len(verify))
    cap = 10 if len(material) >= 3 else 6
    evidence = [f"{len(red)} red flag(s), {len(verify)} verification item(s), {sum(i.status == IssueStatus.CLEAR for i in issues)} clear check(s)"]
    if cap < 10:
        evidence.append("Capped at 6: too few material claims to cross-check")
    return ScoreComponent(key="consistency", name="Claim Consistency", score=_clamp(min(points, cap), 10), max_score=10, evidence=evidence,
                          reasoning="Starts at 10; -4 per red flag, -1 per verification item (max -5).")


def commercial_stage(claims: list[TractionClaim], customers: CustomerEvidence, revenue: RevenueEvidence, retention: int, growth: int,
                     revenue_reliable: bool = True) -> tuple[CommercialStage, str]:
    paying = [c for c in claims if c.evidence_level == 5 and c.paying_demand == "YES"]
    annual = (revenue.annualized_revenue or 0) if revenue_reliable else 0
    count = customers.paying_customer_count or 0
    if paying:
        if (annual >= 3_000_000 or count >= 100) and growth >= 6 and retention >= 6:
            return CommercialStage.SCALING_REVENUE, f"Paying demand at scale ({fmt_money(annual) if annual else f'{count} customers'}) with growth and retention evidence."
        if (annual >= 500_000 or count >= 10) and (retention >= 4 or growth >= 6):
            return CommercialStage.REPEATABLE_REVENUE, "Multiple paying customers with retention or multi-period growth evidence."
        return CommercialStage.EARLY_REVENUE, "Paying customers or revenue are evidenced, but not yet repeatability at scale."
    if any(c.evidence_level == 4 for c in claims) or any(c.category in {C.UNPAID_PILOT, C.PAID_PILOT} for c in claims):
        return CommercialStage.PILOT, "Pilots, orders or signed contracts are evidenced, without recognized revenue."
    if any(c.evidence_level in (2, 3) for c in claims):
        return CommercialStage.VALIDATION, "Intent or usage evidence (LOIs, partnerships, identifiable usage) without pilots or payment."
    return CommercialStage.INTEREST, "Only interest indicators (users, downloads, discussions) or unsupported claims."


def score_traction(claims: list[TractionClaim], customers: CustomerEvidence, revenue: RevenueEvidence, series: list[TimeSeries],
                   issues: list[ConsistencyIssue], deck: DeckDocument) -> TractionScore:
    components = [
        _paying_demand(claims, customers, revenue, issues),
        _revenue_quality(revenue, issues),
        _customer_validation(claims, customers),
        _retention(claims),
        _growth(claims, revenue, series, issues),
        _evidence_quality(claims, deck),
        _consistency(claims, issues),
    ]
    total = sum(c.score for c in components)
    by_key = {c.key: c for c in components}
    revenue_reliable = not any(i.status == IssueStatus.RED_FLAG and i.check in {"ARR reconciliation", "MRR/ARR reconciliation",
                                                                          "Different revenue figures", "Contradictory revenue status"}
                               for i in issues)
    stage, rationale = commercial_stage(claims, customers, revenue, by_key["retention"].score, by_key["growth"].score, revenue_reliable)
    return TractionScore(total=total, components=components, stage=stage, stage_rationale=rationale)
