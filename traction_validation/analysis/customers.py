"""Customer evidence: counts (payment-linked or not), named counterparties and their stated relationships, logos,
testimonials and concentration."""

from __future__ import annotations

import re

from traction_validation.analysis.claims import ClaimExtraction
from traction_validation.models.schemas import (ClaimCategory, CountFact, CustomerEvidence, NamedCounterparty, NOT_DISCLOSED,
                                                SupportingMetric, TractionClaim)
from traction_validation.utils.text import excerpt_of, normalize_for_match

C = ClaimCategory
PAYING = {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}
CUSTOMER_METRICS = {"customers", "paying_customers", "logos"}

RELATIONSHIP_LABELS = {
    C.RECURRING_PAYING_CUSTOMERS: "paying customer", C.ONE_TIME_PAYING_CUSTOMERS: "paying customer", C.PAID_PILOT: "paid pilot",
    C.UNPAID_PILOT: "pilot/trial", C.SIGNED_CONTRACT: "signed contract", C.PURCHASE_ORDER: "purchase order", C.LOI_MOU: "LOI/MOU",
    C.PARTNERSHIP: "partner", C.QUALIFIED_PIPELINE: "pipeline/prospect", C.UNQUALIFIED_PIPELINE: "pipeline/prospect",
    C.USERS: "user", C.USAGE: "user organization", C.REVENUE_UNSUPPORTED: "revenue source (unclear)",
}
CUSTOMER_LIKE = {"paying customer", "customer (relationship not stated)", "signed contract"}
WEAKER = {"pilot/trial", "paid pilot", "LOI/MOU", "pipeline/prospect", "partner", "working with (unspecified)"}


def relationship_of(claim: TractionClaim) -> str:
    if claim.category == C.OTHER:
        if claim.metric == "working_with":
            return "working with (unspecified)"
        if claim.metric in {"logos", "customers"}:
            return "customer (relationship not stated)"
        return "other"
    return RELATIONSHIP_LABELS.get(claim.category, "other")


def name_key(name: str) -> str:
    key = normalize_for_match(name)
    return re.sub(r"\b(?:inc|llc|ltd|corp|corporation|co|company|group|plc|gmbh|the)\b\.?", "", key).strip(" .,")


def _paying_count(claims: list[TractionClaim]) -> tuple[int | None, str]:
    explicit = [c for c in claims if c.metric == "paying_customers" and c.category in PAYING and c.count_value and not c.value_text.endswith("named")]
    if explicit:
        best = max(explicit, key=lambda c: (c.time_period != NOT_DISCLOSED, c.materiality, c.count_value))
        return int(best.count_value), f"Stated as paying on slide {best.slide}"
    linked = [c for c in claims if c.metric in CUSTOMER_METRICS and c.category in PAYING and c.count_value
              and not (c.value_text or "").endswith("named")]
    if linked:
        best = max(linked, key=lambda c: (not c.assumptions, c.materiality, c.count_value))
        basis = (f"Customer count on slide {best.slide} alongside revenue (assumed paying)" if best.assumptions
                 else f"Customer count with payment language on slide {best.slide}")
        return int(best.count_value), basis
    named = [c for c in claims if c.category in PAYING and c.counterparties]
    if named:
        names = {name_key(n) for c in named for n in c.counterparties}
        return len(names), f"{len(names)} named paying customers (minimum count)"
    return None, NOT_DISCLOSED


def build_customer_evidence(claims: list[TractionClaim], extraction: ClaimExtraction, supporting: list[SupportingMetric]) -> CustomerEvidence:
    evidence = CustomerEvidence()
    for claim in claims:
        if claim.metric in CUSTOMER_METRICS and claim.count_value is not None and not (claim.value_text or "").endswith("named"):
            evidence.customer_counts.append(CountFact(label=claim.metric_label, value=claim.count_value, period=claim.time_period,
                                                      slide=claim.slide, excerpt=excerpt_of(claim.claim),
                                                      payment_linked=claim.category in PAYING))
    evidence.paying_customer_count, evidence.paying_customer_basis = _paying_count(claims)

    registry: dict[str, NamedCounterparty] = {}
    for claim in claims:
        relationship = relationship_of(claim)
        for name in claim.counterparties:
            key = name_key(name)
            if not key:
                continue
            entry = registry.setdefault(key, NamedCounterparty(name=name, relationships=[], slides=[]))
            if relationship not in entry.relationships:
                entry.relationships.append(relationship)
            if claim.slide not in entry.slides:
                entry.slides.append(claim.slide)
    for entry in registry.values():
        rels = set(entry.relationships)
        entry.conflicting = bool(rels & CUSTOMER_LIKE) and bool(rels & WEAKER) and "paying customer" not in rels \
            or ("paying customer" in rels and bool(rels & {"LOI/MOU", "pipeline/prospect", "pilot/trial"}))
    evidence.named_counterparties = sorted(registry.values(), key=lambda e: (not e.conflicting, e.slides[0] if e.slides else 0))

    evidence.logo_slides = sorted(set(extraction.logo_slides) | {c.slide for c in claims if c.metric == "logos"})
    evidence.testimonials = extraction.testimonials
    concentration = [m for m in supporting if m.key == "concentration"]
    if concentration:
        evidence.concentration = concentration[0].excerpt if len(concentration[0].excerpt) <= 140 else concentration[0].value_text or concentration[0].excerpt[:140]
        evidence.concentration_slides = sorted({m.slide for m in concentration})
    return evidence
