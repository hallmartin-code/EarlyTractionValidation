"""Vanity metric test: does a non-revenue metric credibly evidence demand in this company's context?

Non-revenue metrics are not dismissed automatically. For a pre-revenue company, named pilots at identifiable
organizations or LOIs with stated volumes can be meaningful validation; cumulative downloads rarely are.
"""

from __future__ import annotations

import re

from traction_validation.analysis.profile import BusinessModel
from traction_validation.models.schemas import ClaimCategory, SupportingMetric, TractionClaim, VanityAssessment

C = ClaimCategory
VANITY_CATEGORIES = {C.USERS, C.USAGE, C.UNQUALIFIED_PIPELINE, C.QUALIFIED_PIPELINE, C.PARTNERSHIP, C.LOI_MOU}
VANITY_METRICS = {"gmv", "logos", "working_with", "grants_awards", "growth", "waitlist", "downloads", "users", "active_users"}


def assess_vanity(claims: list[TractionClaim], supporting: list[SupportingMetric], model: BusinessModel) -> list[VanityAssessment]:
    has_paying = any(c.evidence_level == 5 and c.paying_demand == "YES" for c in claims)
    has_active = any(c.metric == "active_users" for c in claims)
    has_user_retention = any(c.category == C.USAGE and re.search(r"retention|churn|cohort", c.claim, re.I) for c in claims)
    has_take_rate = any(re.search(r"take\s+rate|commission|net\s+revenue", m.excerpt, re.I) for m in supporting) or \
        any(c.metric in {"revenue", "arr"} and c.evidence_level == 5 for c in claims)
    has_conversion = any(m.key == "conversion_rate" for m in supporting)
    b2b = model.b2b_hits > model.b2c_hits
    stage_word = "a revenue-stage" if has_paying else "a pre-revenue"
    results: list[VanityAssessment] = []
    seen: set[tuple[int, str]] = set()
    for claim in claims:
        if claim.category not in VANITY_CATEGORIES and claim.metric not in VANITY_METRICS:
            continue
        if claim.evidence_level >= 4:
            continue
        key = (claim.slide, claim.metric)
        if key in seen:
            continue
        seen.add(key)
        claimed = claim.value_text or claim.claim[:60]
        strength, reason = "WEAK", ""
        named = len(claim.counterparties)
        if claim.metric in {"downloads", "users"} or (claim.category == C.USERS and claim.metric != "waitlist"):
            if has_active and has_user_retention:
                strength, reason = "MODERATE", "Cumulative figure, but the deck also reports active users and retention, which shows continued use."
            else:
                reason = (f"Cumulative/registered figure without active-user or retention data; it does not show continued use "
                          f"or willingness to pay{' by business buyers' if b2b else ''}.")
        elif claim.metric == "active_users":
            if has_user_retention or has_conversion:
                strength, reason = "MODERATE", "Active usage with retention or conversion data is credible engagement evidence, but not payment."
            else:
                reason = "Active users without retention, definition or paid conversion; engagement is not demonstrated over time."
            if b2b and not has_paying:
                reason += " In a B2B model, users are not the buyers."
        elif claim.metric == "waitlist":
            strength = "MODERATE" if has_conversion else "WEAK"
            reason = ("Waitlist with a disclosed conversion rate." if has_conversion else
                      "Waitlist sign-ups cost the prospect nothing; no deposit, pre-order or conversion data is given.")
        elif claim.category == C.UNQUALIFIED_PIPELINE:
            reason = "Unqualified pipeline or discussions: no stage definitions, weighting or historical close rate."
        elif claim.category == C.QUALIFIED_PIPELINE:
            strength = "MODERATE" if has_conversion and claim.value is not None else "WEAK"
            reason = ("Qualified pipeline with a stated conversion rate gives a basis for forecasting closes." if strength == "MODERATE"
                      else "Described as qualified, but qualification criteria and historical conversion are NOT DISCLOSED.")
        elif claim.category == C.LOI_MOU:
            quantified = claim.money_value is not None or re.search(r"\b(?:units|volume|seats|locations|per\s+year|annual)\b", claim.claim, re.I)
            if named and quantified:
                strength, reason = "MODERATE", f"Named counterparties with stated value/volume: meaningful intent for {stage_word} company, but non-binding."
            elif named:
                strength, reason = "MODERATE" if not has_paying else "WEAK", "Named counterparties, but no volumes, pricing or binding terms."
            else:
                reason = "Unnamed LOIs/MOUs without value or volume; intent cannot be assessed."
        elif claim.category == C.PARTNERSHIP:
            reason = ("Named partnership without revenue, volume or commercial terms." if named
                      else "Unnamed partnerships without commercial terms or revenue.")
        elif claim.metric == "gmv":
            strength = "MODERATE" if has_take_rate else "WEAK"
            reason = ("GMV with a disclosed take rate or net revenue." if has_take_rate else
                      "Gross volume without take rate or net revenue; it overstates the company's economic capture.")
        elif claim.metric in {"logos", "working_with"} or (claim.category == C.OTHER and claim.evidence_level == 0 and named):
            reason = "Organization names/logos without a stated commercial relationship; they may be pilots, free users or prospects."
        elif claim.category == C.USAGE:
            if claim.evidence_level == 3:
                strength, reason = "MODERATE", (f"Usage at identifiable organizations is real validation for {stage_word} company, "
                                                "but payment status is NOT DISCLOSED.")
            else:
                reason = "Engagement statistic without a link to retention, conversion or revenue."
        elif claim.metric == "grants_awards":
            reason = "Grants, awards and accelerator selection reflect third-party opinion, not customer demand."
        elif claim.metric == "growth":
            reason = "Growth rate without starting values; small bases produce large percentages."
        else:
            continue
        results.append(VanityAssessment(claim_id=claim.id, metric=claim.metric_label, claimed=claimed, slide=claim.slide,
                                        strength=strength, reason=reason))  # type: ignore[arg-type]
    return results
