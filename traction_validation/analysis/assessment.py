"""Final investor assessment: headline claims, what the evidence shows, conclusion, key findings and bottom line."""

from __future__ import annotations

from collections import Counter

from traction_validation.analysis.describe import claim_brief, join_briefs
from traction_validation.analysis.numbers import fmt_money
from traction_validation.analysis.consistency import OVERSTATEMENT_CHECKS
from traction_validation.analysis.scoring import material_claims
from traction_validation.extractors.base import DeckDocument
from traction_validation.models.schemas import (LEVEL_NAMES, ClaimCategory, CommercialStage, Conclusion, Confidence, ConsistencyIssue,
                                                CustomerEvidence, DiligenceQuestion, EvidenceBucket, FinalAssessment, IssueStatus,
                                                RevenueEvidence, TractionClaim, TractionScore, VanityAssessment)
from traction_validation.utils.text import shorten

C = ClaimCategory
PAYING = {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}

BUCKETS = [
    ("paying", "Confirmed paying demand", [5]),
    ("commitments", "Paid pilots, orders & signed contracts", [4]),
    ("validation", "Unpaid pilots, trials & identifiable usage", [3]),
    ("intent", "LOIs, partnerships & qualified pipeline", [2]),
    ("interest", "Users, downloads & stated pipeline", [1]),
    ("unsupported", "Unsupported or unclear claims", [0]),
]


def headline_claims(claims: list[TractionClaim], limit: int = 5) -> list[TractionClaim]:
    ordered = sorted(claims, key=lambda c: (-c.materiality, c.in_notes, c.slide))
    chosen: list[TractionClaim] = []
    per_metric: Counter[str] = Counter()
    for claim in ordered:
        if claim.metric == "grants_awards" or per_metric[claim.metric] >= 1:
            continue
        if any(o.metric == claim.metric and o.value == claim.value for o in chosen):
            continue
        chosen.append(claim)
        per_metric[claim.metric] += 1
        if len(chosen) == limit:
            break
    return chosen


def _buckets(claims: list[TractionClaim]) -> list[EvidenceBucket]:
    buckets = []
    for key, label, levels in BUCKETS:
        members = sorted([c for c in claims if c.evidence_level in levels and not (key == "paying" and c.paying_demand != "YES")],
                         key=lambda c: -c.materiality)
        if key == "paying" and not members:
            summary = "NOT DISCLOSED: no claim establishes paying customers or recognized revenue."
        elif not members:
            summary = "None claimed."
        else:
            summary = join_briefs(members, 3)
            if key == "paying":
                low = [c for c in members if c.confidence == Confidence.LOW]
                if low and len(low) == len(members):
                    summary += " (all low confidence)"
            if key == "unsupported":
                summary = f"{len(members)} claim(s): " + summary
        buckets.append(EvidenceBucket(key=key, label=label, levels=levels, summary=summary, claim_ids=[c.id for c in members]))
    return buckets


def _conclusion(claims: list[TractionClaim], issues: list[ConsistencyIssue], score: TractionScore, deck: DeckDocument,
                headline: list[TractionClaim]) -> Conclusion:
    material = material_claims(claims)
    red = [i for i in issues if i.status == IssueStatus.RED_FLAG]
    overstatement = [i for i in red if i.check in OVERSTATEMENT_CHECKS]
    misleading_headline = [c for c in headline if c.misleading_terminology]
    max_level = max((c.evidence_level for c in claims), default=0)
    paying_confident = any(c.evidence_level == 5 and c.paying_demand == "YES" and c.confidence in (Confidence.HIGH, Confidence.MEDIUM)
                           for c in claims)
    if deck.text_slide_count == 0 or not claims or (score.total < 20 and max_level <= 1 and len(material) < 3):
        return Conclusion.INSUFFICIENT
    if overstatement or len(red) >= 2 or (len(misleading_headline) >= 2 and max((c.evidence_level for c in headline), default=0) <= 3):
        return Conclusion.OVERSTATED
    if score.total >= 75 and not red and paying_confident:
        return Conclusion.SUBSTANTIATED
    if score.total >= 55 and not red and max_level >= 4:
        return Conclusion.MOSTLY_SUBSTANTIATED
    if score.total < 25 and max_level <= 2:
        return Conclusion.INSUFFICIENT
    return Conclusion.REQUIRES_VERIFICATION


def _strongest(claims: list[TractionClaim]) -> TractionClaim | None:
    return max(claims, key=lambda c: (c.evidence_level, c.paying_demand == "YES", c.confidence == Confidence.HIGH, c.materiality), default=None)


def _rationale(conclusion: Conclusion, claims: list[TractionClaim], issues: list[ConsistencyIssue], score: TractionScore,
               revenue: RevenueEvidence) -> str:
    strongest = _strongest(claims)
    red = [i for i in issues if i.status == IssueStatus.RED_FLAG]
    verify = [i for i in issues if i.status == IssueStatus.VERIFY]
    first = (f"The strongest evidence is {claim_brief(strongest)}, classified L{strongest.evidence_level} "
             f"({LEVEL_NAMES[strongest.evidence_level].lower()})." if strongest else "The deck makes no identifiable traction claims.")
    if conclusion == Conclusion.OVERSTATED:
        second = f"The presentation overstates it: {red[0].title.rstrip('.')}." if red else \
            "Several headline claims describe pilots, LOIs or pipeline in customer or revenue terms."
    elif conclusion == Conclusion.SUBSTANTIATED:
        second = "Revenue and customer figures are dated, consistent across slides and supported by retention or growth data."
    elif conclusion == Conclusion.MOSTLY_SUBSTANTIATED:
        second = (f"Figures are broadly consistent, but {len(verify)} item(s) still need verification." if verify else
                  "Figures are consistent across slides, but gaps in revenue-quality, retention or customer detail remain.")
    elif conclusion == Conclusion.INSUFFICIENT:
        second = "There is too little dated, quantified evidence of commercial demand to judge the traction story."
    else:
        missing = ([t.attribute.lower() for t in revenue.quality_tests if t.status == "NOT DISCLOSED"][:3] if revenue.revenue_claimed
                   else ["no revenue or paying customers"])
        second = (f"Key support is missing ({', '.join(missing)}) and {len(verify)} item(s) need verification." if missing
                  else f"{len(verify) + len(red)} consistency item(s) need verification before the figures can be relied on.")
    third = f"Score {score.total}/100; commercial stage: {score.stage.value}."
    return " ".join([first, second, third])


def _key_findings(claims: list[TractionClaim], headline: list[TractionClaim], customers: CustomerEvidence, revenue: RevenueEvidence,
                  issues: list[ConsistencyIssue], vanity: list[VanityAssessment], score: TractionScore) -> list[str]:
    findings: list[str] = []
    paying = sorted([c for c in claims if c.evidence_level == 5 and c.paying_demand == "YES"], key=lambda c: -c.materiality)
    if paying:
        revenue_red = [i for i in issues if i.status == IssueStatus.RED_FLAG
                       and i.check in {"ARR reconciliation", "MRR/ARR reconciliation", "Different revenue figures", "Contradictory revenue status"}]
        if revenue_red:
            text = f"Paying demand is claimed ({join_briefs(paying, 2)}) but does not hold up: {revenue_red[0].title.rstrip('.')}"
        else:
            text = f"Paying demand is evidenced by {join_briefs(paying, 2)}"
            if customers.paying_customer_count is not None:
                text += f"; paying customers: {customers.paying_customer_count} ({customers.paying_customer_basis.lower()})"
        findings.append(text + ".")
    else:
        strongest = _strongest(claims)
        findings.append("No paying customers or recognized revenue are evidenced" +
                        (f"; the strongest evidence is {claim_brief(strongest)} (L{strongest.evidence_level})." if strongest else "."))

    reclassified = [c for c in headline if c.misleading_terminology]
    if reclassified:
        example = reclassified[0]
        findings.append(f"{len(reclassified)} of {len(headline)} headline claims use stronger language than the evidence supports; "
                        f"e.g. {claim_brief(example)} is {example.category_label.lower()}.")

    reconciliation = next((i for i in issues if i.check in {"ARR reconciliation", "MRR/ARR reconciliation"}), None)
    if reconciliation and reconciliation.status != IssueStatus.CLEAR:
        findings.append(f"Recurring revenue does not reconcile: {shorten(reconciliation.detail, 150)}")
    elif reconciliation:
        findings.append(f"Recurring revenue reconciles with deck figures: {shorten(reconciliation.detail, 140)}")
    elif revenue.revenue_claimed:
        missing = [t.attribute.lower() for t in revenue.quality_tests if t.status == "NOT DISCLOSED"]
        if missing:
            findings.append(f"Revenue quality is thinly supported: {', '.join(missing[:4])} not disclosed.")

    retention = next((c for c in score.components if c.key == "retention"), None)
    if retention and retention.score == 0 and paying:
        findings.append("No retention, churn, renewal or repeat-purchase data, so repeatability is unproven.")
    elif retention and retention.evidence:
        findings.append(f"Retention evidence: {shorten('; '.join(retention.evidence), 120)}.")

    weak = [v for v in vanity if v.strength == "WEAK"]
    if weak:
        by_id = {c.id: c for c in claims}
        items = ", ".join(claim_brief(by_id[v.claim_id], with_slide=False) if v.claim_id in by_id else v.claimed for v in weak[:2])
        findings.append(f"Non-revenue indicators ({shorten(items, 70)}) show interest but not willingness to pay: {shorten(weak[0].reason, 90)}")
    return [shorten(f, 230) for f in findings[:5]]


def _briefs(claims: list[TractionClaim], limit: int = 2) -> str:
    return join_briefs(claims, limit, show_more=False)


def _bottom_line(conclusion: Conclusion, claims: list[TractionClaim], issues: list[ConsistencyIssue], score: TractionScore,
                 revenue: RevenueEvidence, questions: list[DiligenceQuestion]) -> str:
    red = [i for i in issues if i.status == IssueStatus.RED_FLAG]
    red_claims = {cid for i in red for cid in i.claim_ids}
    paying = sorted([c for c in claims if c.evidence_level == 5 and c.paying_demand == "YES"], key=lambda c: -c.materiality)
    revenue_red = any(i.check in {"ARR reconciliation", "MRR/ARR reconciliation", "Different revenue figures", "Contradictory revenue status"}
                      for i in red)
    reliable = [c for c in paying if c.id not in red_claims and c.confidence != Confidence.LOW
                and not (revenue_red and (c.metric in {"arr", "mrr", "revenue"} or c.assumptions))]
    commitments = [c for c in claims if c.evidence_level in (3, 4) and c.id not in red_claims]
    stage = score.stage.value.lower()
    requested = questions[0].evidence_requested[0] if questions and questions[0].evidence_requested else "Source documents"
    ask = f"the evidence requested in the investor questions ({requested[0].lower() + requested[1:] if not requested[:3].isupper() else requested})"
    if conclusion == Conclusion.SUBSTANTIATED:
        return (f"The deck demonstrates genuine commercial traction at the {stage} stage: {_briefs(reliable or paying, 2)}, "
                "with figures that are dated and consistent across slides. Remaining diligence is confirmatory.")
    if conclusion == Conclusion.MOSTLY_SUBSTANTIATED:
        return (f"Commercial traction is real but not fully evidenced: {_briefs(reliable or paying, 2)}. "
                f"Review {ask} before relying on the figures.")
    if conclusion == Conclusion.OVERSTATED:
        issues_text = "; ".join(i.title.rstrip(".") for i in red[:2]) or "headline wording overstates weaker evidence"
        verified = (_briefs(reliable, 2) if reliable else
                    f"pilots and commitments ({_briefs(commitments, 2)})" if commitments else "no paying demand that reconciles with the deck's own figures")
        return (f"The traction story overstates the evidence ({issues_text}). Verifiable commercial progress: {verified}. "
                f"Treat the company as {stage}-stage until {ask} has been provided and reconciled.")
    if conclusion == Conclusion.INSUFFICIENT:
        shown = f"; the strongest indicators are {_briefs(sorted(claims, key=lambda c: -c.evidence_level), 2)}" if claims else ""
        return (f"The deck does not provide enough evidence to establish commercial demand{shown}. "
                f"Obtain {ask} before forming a view on traction.")
    annual = f" (annualized {fmt_money(revenue.annualized_revenue)})" if revenue.annualized_revenue and reliable else ""
    shown = _briefs(reliable, 2) + annual if reliable else (_briefs(commitments, 2) if commitments else _briefs(paying, 2) or "limited indicators")
    return (f"The deck points to {shown}, but the supporting detail is incomplete. "
            f"The traction story is plausible at the {stage} stage only once {ask} has been reviewed.")


def build_assessment(claims: list[TractionClaim], customers: CustomerEvidence, revenue: RevenueEvidence, vanity: list[VanityAssessment],
                     issues: list[ConsistencyIssue], score: TractionScore, deck: DeckDocument, headline: list[TractionClaim],
                     questions: list[DiligenceQuestion]) -> FinalAssessment:
    conclusion = _conclusion(claims, issues, score, deck, headline)
    by_id = {c.id: c for c in claims}
    priority = sorted([i for i in issues if i.status != IssueStatus.CLEAR],
                      key=lambda i: (i.status != IssueStatus.RED_FLAG, -max((by_id[c].materiality for c in i.claim_ids if c in by_id), default=0)))
    return FinalAssessment(
        conclusion=conclusion,
        rationale=_rationale(conclusion, claims, issues, score, revenue),
        bottom_line=_bottom_line(conclusion, claims, issues, score, revenue, questions),
        headline_claim_ids=[c.id for c in headline],
        evidence_shows=_buckets(claims),
        key_findings=_key_findings(claims, headline, customers, revenue, issues, vanity, score),
        priority_issue_ids=[i.id for i in priority[:6]],
    )


__all__ = ["build_assessment", "headline_claims", "CommercialStage"]
