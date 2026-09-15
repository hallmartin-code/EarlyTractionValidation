"""Commercial traction funnel: Leads → Qualified Opportunities → LOIs/MOUs → Pilots → Paid Pilots → Contracts →
Paying Customers → Renewals/Expansion. Counts only where the deck states them; conversion only between adjacent disclosed stages."""

from __future__ import annotations

from traction_validation.models.schemas import (ClaimCategory, CommercialFunnel, CustomerEvidence, FunnelStage, SourceRef,
                                                SupportingMetric, TractionClaim)
from traction_validation.analysis.numbers import fmt_count

C = ClaimCategory

STAGES: list[tuple[str, set[ClaimCategory], set[str] | None]] = [
    ("Leads", {C.UNQUALIFIED_PIPELINE}, None),
    ("Qualified Opportunities", {C.QUALIFIED_PIPELINE}, None),
    ("LOIs / MOUs", {C.LOI_MOU}, None),
    ("Pilots", {C.UNPAID_PILOT}, None),
    ("Paid Pilots", {C.PAID_PILOT}, None),
    ("Contracts", {C.SIGNED_CONTRACT, C.PURCHASE_ORDER}, None),
    ("Paying Customers", set(), None),
    ("Renewals / Expansion", {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}, {"revenue_retention", "expansion", "repeat"}),
]


def build_funnel(claims: list[TractionClaim], customers: CustomerEvidence, supporting: list[SupportingMetric]) -> CommercialFunnel:
    funnel = CommercialFunnel()
    for name, categories, metrics in STAGES:
        stage = FunnelStage(name=name)
        if name == "Paying Customers":
            if customers.paying_customer_count is not None:
                stage.count = float(customers.paying_customer_count)
                assumed = "assumed" in customers.paying_customer_basis or "minimum" in customers.paying_customer_basis
                stage.basis = "named" if "named" in customers.paying_customer_basis else "stated"
                stage.display = fmt_count(stage.count) + (" (assumed)" if assumed else "")
                stage.slides = [c.slide for c in claims if c.category in {C.RECURRING_PAYING_CUSTOMERS, C.ONE_TIME_PAYING_CUSTOMERS}
                                and c.count_value == stage.count][:3]
            funnel.stages.append(stage)
            continue
        matching = [c for c in claims if c.category in categories and (metrics is None or c.metric in metrics)
                    and (metrics is not None or c.metric not in {"revenue_retention", "expansion", "repeat", "churn"})]
        counted = [c for c in matching if c.count_value is not None and c.unit == "count"]
        if metrics is not None:
            counted = [c for c in matching if c.count_value is not None]
            if not counted and matching:
                stage.display = "; ".join(f"{c.value_text or 'mentioned'} {c.metric_label.lower()}" for c in matching[:2])
                stage.basis = "stated"
                stage.slides = sorted({c.slide for c in matching})
                funnel.stages.append(stage)
                continue
        if counted:
            best = max(counted, key=lambda c: (c.count_value, c.materiality))
            stage.count = best.count_value
            stage.basis = "named" if (best.value_text or "").endswith("named") else "stated"
            stage.display = fmt_count(best.count_value) + (" named" if stage.basis == "named" else "")
            stage.slides = sorted({c.slide for c in counted})
        elif matching:
            stage.display = "Referenced, count not disclosed"
            stage.slides = sorted({c.slide for c in matching})
        funnel.stages.append(stage)

    for previous, current in zip(funnel.stages, funnel.stages[1:]):
        if previous.count is None or current.count is None or previous.count == 0:
            continue
        rate = current.count / previous.count
        current.conversion_from_previous = (f"{rate:.0%} implied (assumes same cohort and period)" if rate <= 1
                                            else "Not comparable (later stage exceeds earlier stage; different cohorts or periods)")
    funnel.stated_conversion_rates = [SourceRef(slide=m.slide, excerpt=m.excerpt) for m in supporting if m.key == "conversion_rate"]
    disclosed = funnel.disclosed_stage_count
    funnel.notes.append(f"{disclosed} of {len(funnel.stages)} funnel stages have a disclosed count; missing stages are shown as Not disclosed.")
    if disclosed >= 2 and not any("implied" in s.conversion_from_previous for s in funnel.stages):
        funnel.notes.append("No two adjacent stages are disclosed, so no stage-to-stage conversion is calculated.")
    return funnel
