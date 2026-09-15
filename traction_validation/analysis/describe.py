"""Short, consistent descriptions of claims for findings, tables and the PDF."""

from __future__ import annotations

from traction_validation.models.schemas import NOT_DISCLOSED, ClaimCategory, TractionClaim
from traction_validation.utils.text import shorten

C = ClaimCategory
METRIC_NOUNS = {
    "arr": "ARR", "mrr": "MRR", "revenue": "revenue", "bookings": "bookings", "gmv": "GMV", "paid_pilots": "paid pilots",
    "purchase_orders": "POs/deposits", "contracts": "signed contracts", "units_sold": "units/orders", "repeat": "repeat purchase",
    "revenue_retention": "retention", "expansion": "expansion", "churn": "churn", "paying_customers": "paying customers",
    "lois": "LOIs/MOUs", "pilots": "pilots/trials", "qualified_pipeline": "qualified pipeline", "pipeline": "pipeline",
    "partnerships": "partnerships", "logos": "customer names/logos", "working_with": "'working with' orgs", "customers": "customers",
    "active_users": "active users", "waitlist": "waitlist", "downloads": "downloads", "users": "users", "usage": "usage",
    "growth": "growth", "grants_awards": "grants/awards",
}
# When a revenue-type metric is reclassified, describe it by what it actually is.
RECLASSIFIED_NOUNS = {
    C.LOI_MOU: ("in LOIs/MOUs", "LOIs (described as revenue)"),
    C.QUALIFIED_PIPELINE: ("qualified pipeline", "Pipeline (described as revenue)"),
    C.UNQUALIFIED_PIPELINE: ("pipeline", "Pipeline (described as revenue)"),
    C.PAID_PILOT: ("pilot revenue", "Pilot revenue"),
    C.SIGNED_CONTRACT: ("contracted value", "Contracted value"),
    C.PURCHASE_ORDER: ("bookings/orders", "Bookings / orders"),
}
REVENUE_METRICS = {"arr", "mrr", "revenue", "bookings"}


def _reclassified(claim: TractionClaim) -> tuple[str, str] | None:
    if claim.metric in REVENUE_METRICS and claim.category in RECLASSIFIED_NOUNS and not (claim.metric == "bookings" and claim.category == C.PURCHASE_ORDER):
        return RECLASSIFIED_NOUNS[claim.category]
    return None


def display_metric(claim: TractionClaim) -> str:
    reclassified = _reclassified(claim)
    return reclassified[1] if reclassified else claim.metric_label


def claim_brief(claim: TractionClaim, with_slide: bool = True, limit: int = 44) -> str:
    reclassified = _reclassified(claim)
    noun = reclassified[0] if reclassified else METRIC_NOUNS.get(claim.metric, claim.metric_label.lower())
    if claim.value_text and claim.value_text.endswith(" named"):
        text = f"{claim.value_text.removesuffix(' named')} named {noun}"
    elif claim.value_text:
        text = f"{claim.value_text} {noun}"
    else:
        text = shorten(claim.claim, limit)
    if claim.metric == "revenue" and not reclassified and claim.time_period != NOT_DISCLOSED and "slide-level" not in claim.time_period:
        text += f" ({shorten(claim.time_period, 18)})"
    return text + (f" (S{claim.slide})" if with_slide else "")


def join_briefs(claims: list[TractionClaim], limit: int = 3, show_more: bool = True) -> str:
    """Join claim briefs, merging identical figures reported on several slides: '$1.2M ARR (S2, S5)'."""
    grouped: dict[str, list[int]] = {}
    for claim in claims:
        slides = grouped.setdefault(claim_brief(claim, with_slide=False), [])
        if claim.slide not in slides:
            slides.append(claim.slide)
    briefs = [f"{brief} (S{', S'.join(map(str, sorted(slides)))})" for brief, slides in grouped.items()]
    if len(briefs) <= limit or not show_more:
        return "; ".join(briefs[:limit])
    return "; ".join(briefs[:limit]) + f"; +{len(briefs) - limit} more"
