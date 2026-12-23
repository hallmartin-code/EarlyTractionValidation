"""Diligence questions: one per claim, missing information per claim, and the five highest-priority deck questions."""

from __future__ import annotations

from dataclasses import dataclass

from traction_validation.analysis.describe import METRIC_NOUNS
from traction_validation.models.schemas import (ClaimCategory, ConsistencyIssue, CustomerEvidence, DiligenceQuestion, IssueStatus,
                                                NOT_DISCLOSED, RevenueEvidence, TractionClaim)
from traction_validation.utils.text import join_names

C = ClaimCategory


def claim_question(claim: TractionClaim) -> str:
    s, v = claim.slide, claim.value_text
    names = join_names(claim.counterparties)
    who = f" ({names})" if names else ""
    noun = METRIC_NOUNS.get(claim.metric, "figure")
    cat = claim.category
    if cat == C.RECURRING_PAYING_CUSTOMERS:
        if claim.metric in {"arr", "mrr"}:
            return (f"Please provide a customer-level {claim.metric.upper()} schedule supporting the {v} on slide {s}, dated, and separating "
                    "subscription revenue from pilots, services and one-time fees.")
        if claim.metric in {"revenue_retention", "churn", "expansion"}:
            return f"Please provide cohort-level gross and net revenue retention and logo churn supporting the {v or noun} on slide {s}."
        if claim.metric == "revenue" or claim.unit == "usd":
            return (f"Please provide monthly recognized revenue behind the {v or noun} {noun} on slide {s}, by customer, separating "
                    "subscription revenue from pilots, services and one-time fees.")
        return (f"Of the {v or ''} customers on slide {s}{who}, how many are paying today, and what is each one's annual contract "
                "value and renewal date?").replace("the  customers", "the customers")
    if cat == C.ONE_TIME_PAYING_CUSTOMERS:
        return (f"Please provide monthly revenue for the last 12–24 months behind the {v or noun} on slide {s}, split by customer "
                "and by first-time versus repeat purchases.")
    if cat == C.PAID_PILOT:
        return f"For the paid pilots on slide {s}{who}, what are the fees, durations, success criteria and terms for converting to production?"
    if cat == C.UNPAID_PILOT:
        return (f"For the pilots/trials on slide {s}{who}, which are paid, what are their start and end dates and success criteria, "
                "and which have committed to a paid contract?")
    if cat == C.SIGNED_CONTRACT:
        return f"Please share the contracts on slide {s}{who}: total and annual value, term, termination rights and the date revenue starts."
    if cat == C.PURCHASE_ORDER:
        return f"Please provide the orders/deposits on slide {s} with amounts, delivery dates, payment status and cancellation or refund terms."
    if cat == C.LOI_MOU:
        return (f"Please share the LOIs/MOUs on slide {s}{who}: are any binding, what volumes and prices do they state, and what "
                "must happen for them to convert into contracts?")
    if cat == C.PARTNERSHIP:
        return f"What commercial terms govern the partnership(s) on slide {s}{who}, and what revenue or customer volume has each produced?"
    if cat == C.QUALIFIED_PIPELINE:
        return (f"How is the {v or 'qualified'} pipeline on slide {s} qualified and weighted by stage, and what share of comparable "
                "pipeline has historically closed?")
    if cat == C.UNQUALIFIED_PIPELINE:
        return (f"Please break down the {v or ''} pipeline on slide {s} by stage, expected close date and named account, with historical "
                "pipeline-to-close conversion.").replace("the  pipeline", "the pipeline")
    if cat == C.USERS:
        return (f"Of the {v or ''} {noun} on slide {s}, how many were active in the last 30 days, what are 30- and 90-day cohort "
                "retention, and how many pay?").replace("the  ", "the ")
    if cat == C.USAGE:
        return f"How is the usage on slide {s}{who} measured, and how has it translated into paid conversion or revenue?"
    if cat == C.REVENUE_UNSUPPORTED:
        return (f"What period does the revenue claim on slide {s} cover, what generated it, and how much is recognized versus "
                "contracted and recurring versus one-time?")
    if claim.metric == "gmv":
        return f"What take rate and net revenue correspond to the {v} GMV on slide {s}?"
    if claim.metric in {"logos", "working_with", "customers"}:
        subject = f"{len(claim.counterparties)} organizations" if claim.counterparties else f"{v} customers" if v else "organizations"
        return (f"Of the {subject} shown on slide {s}, how many have paid the company, how many are in pilots, and how many are "
                "represented only by LOIs or discussions?")
    return f"Please provide the underlying data, definition and period for the claim on slide {s}."


@dataclass
class DeckFlags:
    has_paying_count: bool = False
    has_concentration: bool = False
    has_retention: bool = False
    has_churn: bool = False
    has_pricing: bool = False
    has_active_users: bool = False
    has_conversion: bool = False
    has_take_rate: bool = False


_MISSING_BY_CATEGORY: dict[ClaimCategory, list[tuple[str, str | None]]] = {
    C.RECURRING_PAYING_CUSTOMERS: [("Measurement date / period", "period"), ("Paying customer count", "has_paying_count"),
                                   ("Customer concentration", "has_concentration"), ("Churn / retention", "has_retention"),
                                   ("Recognized vs contracted split", None)],
    C.ONE_TIME_PAYING_CUSTOMERS: [("Revenue period", "period"), ("Recurring vs one-time split", None), ("Repeat purchase rate", "has_retention"),
                                  ("Customer concentration", "has_concentration")],
    C.PAID_PILOT: [("Pilot fees and duration", None), ("Conversion terms to production", "has_conversion")],
    C.UNPAID_PILOT: [("Payment status", None), ("Success criteria and timeline", None), ("Conversion commitment", "has_conversion")],
    C.SIGNED_CONTRACT: [("Contract value and term", None), ("Revenue start date", None), ("Termination rights", None)],
    C.PURCHASE_ORDER: [("Order value and delivery date", None), ("Payment and cancellation terms", None)],
    C.LOI_MOU: [("Binding status", None), ("Stated volume / price", None), ("Conditions to conversion", None)],
    C.PARTNERSHIP: [("Commercial terms", None), ("Revenue produced by the partnership", None)],
    C.QUALIFIED_PIPELINE: [("Stage definitions and weighting", None), ("Historical pipeline conversion", "has_conversion")],
    C.UNQUALIFIED_PIPELINE: [("Qualification criteria", None), ("Named accounts and stages", None), ("Historical conversion", "has_conversion")],
    C.USERS: [("Active users", "has_active_users"), ("Cohort retention", "has_retention"), ("Paid conversion", "has_conversion")],
    C.USAGE: [("Metric definition", None), ("Link to paid conversion or revenue", None)],
    C.REVENUE_UNSUPPORTED: [("Revenue figure and period", "period"), ("Source of revenue (customers, pricing)", "has_pricing")],
    C.OTHER: [("Commercial relationship / payment status", None), ("Period", "period")],
}


def claim_missing(claim: TractionClaim, flags: DeckFlags) -> list[str]:
    missing = []
    for label, flag in _MISSING_BY_CATEGORY.get(claim.category, []):
        if flag == "period":
            if claim.time_period == NOT_DISCLOSED:
                missing.append(label)
            continue
        if flag and getattr(flags, flag, False):
            continue
        missing.append(label)
    if claim.metric == "gmv" and not flags.has_take_rate:
        missing.append("Take rate / net revenue")
    if claim.unit is None and claim.category not in {C.OTHER} and not claim.counterparties:
        missing.append("Quantified figure")
    return missing


def build_questions(claims: list[TractionClaim], issues: list[ConsistencyIssue], revenue: RevenueEvidence, customers: CustomerEvidence,
                    headline_ids: list[str], limit: int = 5) -> list[DiligenceQuestion]:
    candidates: list[DiligenceQuestion] = []
    by_id = {c.id: c for c in claims}
    for order, issue in enumerate(i for i in issues if i.status != IssueStatus.CLEAR and i.question):
        base = 100 if issue.status == IssueStatus.RED_FLAG else 60
        weight = max((by_id[c].materiality for c in issue.claim_ids if c in by_id), default=5)
        candidates.append(DiligenceQuestion(rank=0, question=issue.question, rationale=f"{issue.status.value}: {issue.title}",
                                            evidence_requested=_evidence_for_check(issue.check), slides=issue.slides,
                                            related_ids=[issue.id, *issue.claim_ids], priority=base + weight - order * 0.1))
    for claim in claims:
        weak_headline = claim.id in headline_ids and (claim.evidence_level <= 3 or claim.misleading_terminology)
        strong_unverified = claim.evidence_level == 5 and claim.id in headline_ids and claim.confidence.value != "High"
        if weak_headline or strong_unverified:
            candidates.append(DiligenceQuestion(
                rank=0, question=claim.diligence_question,
                rationale=f"Headline claim classified as L{claim.evidence_level} {claim.category_label.lower()} (confidence {claim.confidence.value.lower()}).",
                evidence_requested=claim.missing_information[:3], slides=[claim.slide], related_ids=[claim.id],
                priority=55 + claim.materiality + (8 if claim.misleading_terminology else 0)))
    if revenue.revenue_claimed:
        tests = {t.attribute: t for t in revenue.quality_tests}
        if tests.get("Customer concentration") and tests["Customer concentration"].status == "NOT DISCLOSED":
            candidates.append(DiligenceQuestion(rank=0, question="What share of revenue comes from the largest customer and the top three "
                                                "customers, and are any of them related parties or on short-term contracts?",
                                                rationale="Revenue concentration is NOT DISCLOSED.", evidence_requested=["Revenue by customer"],
                                                priority=48))
        if tests.get("Renewals / retention") and tests["Renewals / retention"].status == "NOT DISCLOSED" \
                and tests.get("Churn") and tests["Churn"].status == "NOT DISCLOSED":
            candidates.append(DiligenceQuestion(rank=0, question="Please provide gross and net revenue retention and logo churn by annual "
                                                "cohort since the first paying customer.", rationale="No retention, renewal or churn data is disclosed.",
                                                evidence_requested=["Cohort retention table"], priority=46))
        if tests.get("Revenue period") and tests["Revenue period"].status != "DISCLOSED":
            candidates.append(DiligenceQuestion(rank=0, question="Please provide monthly recognized revenue for the last 24 months from "
                                                "management accounts, reconciled to the figures in the deck.",
                                                rationale="Revenue figures are not tied to a clear period.", evidence_requested=["Monthly P&L"],
                                                priority=52))
    elif not any(c.evidence_level >= 4 for c in claims):
        candidates.append(DiligenceQuestion(rank=0, question="Beyond the deck, what evidence of willingness to pay exists (paid pilots, "
                                            "purchase orders, deposits or signed LOIs with pricing), and can you share the documents?",
                                            rationale="No paying demand or commercial commitment is evidenced in the deck.",
                                            evidence_requested=["Paid pilot agreements", "Signed LOIs", "Purchase orders"], priority=58))
    if customers.paying_customer_count is None and any(c.evidence_level == 5 for c in claims):
        candidates.append(DiligenceQuestion(rank=0, question="How many distinct customers paid the company in each of the last four "
                                            "quarters, and what did each pay?", rationale="Paying customer count is NOT DISCLOSED.",
                                            evidence_requested=["Customer revenue list by quarter"], priority=50))

    candidates.sort(key=lambda q: -q.priority)
    chosen: list[DiligenceQuestion] = []
    seen_text: set[str] = set()
    covered: set[str] = set()
    for q in candidates + _fallback_questions(claims, revenue, customers):
        key = q.question.strip().lower()
        related = {r for r in q.related_ids if r.startswith("C")}
        if key in seen_text or (related and related & covered):
            continue
        chosen.append(q)
        seen_text.add(key)
        covered |= related
        if len(chosen) == limit:
            break
    for rank, q in enumerate(chosen, start=1):
        q.rank = rank
    return chosen


def _fallback_questions(claims: list[TractionClaim], revenue: RevenueEvidence, customers: CustomerEvidence) -> list[DiligenceQuestion]:
    """Evidence requests used to complete the five questions when the deck produces fewer issue- or claim-driven ones."""
    categories = {c.category for c in claims}
    out: list[DiligenceQuestion] = []

    def add(question: str, rationale: str, evidence: list[str], priority: float) -> None:
        out.append(DiligenceQuestion(rank=0, question=question, rationale=rationale, evidence_requested=evidence, priority=priority))

    if revenue.revenue_claimed:
        add("Please provide monthly recognized revenue and paying-customer counts for the last 24 months from management accounts, "
            "reconciled to the figures in the deck.", "Independent confirmation of the revenue trajectory.", ["Monthly management accounts"], 30)
        add("Please provide a customer list with contract start date, annual value, renewal date and status (paying, pilot or LOI) for "
            "every customer referenced in the deck.", "Ties each customer claim to a commercial relationship.", ["Customer contract register"], 28)
        add("Which three customers can we speak with as references, including one that has renewed and one that reduced or cancelled?",
            "References test satisfaction and renewal intent.", ["Reference contacts"], 22)
    if categories & {C.UNPAID_PILOT, C.PAID_PILOT}:
        add("What are the success criteria, timelines and pricing for converting each pilot into a paid production contract, and how many "
            "pilots have converted to date?", "Pilot-to-paid conversion is the key unproven step.", ["Pilot agreements", "Conversion history"], 27)
    if C.LOI_MOU in categories:
        add("What volumes, prices and conditions do the LOIs specify, and which counterparties have budget approved for a purchase this year?",
            "LOIs are non-binding; budget and conditions determine conversion.", ["LOI documents"], 26)
    if categories & {C.USERS, C.USAGE}:
        add("How many users were active in each of the last six months, and what share of a monthly cohort is still active after 90 days?",
            "Distinguishes cumulative sign-ups from sustained usage.", ["Monthly active users", "Cohort retention"], 25)
    if categories & {C.QUALIFIED_PIPELINE, C.UNQUALIFIED_PIPELINE}:
        add("What share of opportunities that entered the pipeline 6–12 months ago has closed, and at what average deal size?",
            "Historical conversion is needed to value pipeline.", ["Closed-won/lost history"], 24)
    add("Please provide a dated KPI table covering customers, revenue, pilots and pipeline for each of the last six quarters.",
        "A dated history makes the traction claims testable.", ["Quarterly KPI table"], 18)
    add("How many customer conversations, demos or trials has the company run in the last 90 days, and with what outcomes?",
        "Shows the current level of market engagement.", ["Sales activity log"], 17)
    add("What would a customer pay for the product today, and has any customer agreed to that price in writing?",
        "Tests willingness to pay at the stated price.", ["Signed order forms or quotes"], 15)
    add("Which customers or prospects behind the traction described in the deck can we contact directly?",
        "Direct conversations validate demand.", ["Customer contacts"], 14)
    return sorted(out, key=lambda q: -q.priority)


def _evidence_for_check(check: str) -> list[str]:
    return {
        "ARR reconciliation": ["Customer-level ARR schedule", "Signed order forms"],
        "MRR/ARR reconciliation": ["Monthly MRR roll-forward"],
        "Different revenue figures": ["Management accounts", "Revenue definitions"],
        "Inconsistent customer counts": ["Customer list with status (paying/pilot/LOI)"],
        "Pipeline presented as revenue": ["Pipeline report by stage", "Invoices"],
        "Pilots presented as customers": ["Pilot agreements", "Production contracts"],
        "LOIs presented as contracts": ["LOI documents", "Executed contracts"],
        "Cumulative metrics presented as current": ["Monthly active users", "Cohort retention"],
        "Gross metrics without net economics": ["Take rate", "Net revenue by month"],
        "Growth without starting values": ["Monthly metric history"],
        "Undated traction claims": ["Dated KPI table"],
        "Forecast blended with historical": ["Actuals from management accounts", "Forecast assumptions"],
        "Customer logos without relationship": ["Customer revenue list", "Pilot/LOI register"],
        "Counterparty relationship conflict": ["Contracts or pilot agreements for named organizations"],
        "Contradictory revenue status": ["Management accounts"],
    }.get(check, [])
