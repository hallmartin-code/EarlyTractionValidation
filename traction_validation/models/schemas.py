"""Structured schemas for the traction validation analysis.

Every material conclusion carries slide provenance (`slide`, `slides`, `excerpt`) so it can be
traced back to the source deck. Missing values are represented explicitly as ``NOT DISCLOSED``
and ambiguous ones as ``REQUIRES VERIFICATION``; nothing is silently filled in.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

NOT_DISCLOSED = "NOT DISCLOSED"
REQUIRES_VERIFICATION = "REQUIRES VERIFICATION"


class ClaimCategory(str, Enum):
    RECURRING_PAYING_CUSTOMERS = "recurring_paying_customers"
    ONE_TIME_PAYING_CUSTOMERS = "one_time_paying_customers"
    PAID_PILOT = "paid_pilot"
    UNPAID_PILOT = "unpaid_pilot"
    SIGNED_CONTRACT = "signed_contract_not_revenue"
    PURCHASE_ORDER = "purchase_order"
    LOI_MOU = "loi_mou"
    PARTNERSHIP = "partnership_no_revenue"
    QUALIFIED_PIPELINE = "qualified_pipeline"
    UNQUALIFIED_PIPELINE = "unqualified_pipeline"
    USERS = "users_registrations_downloads"
    USAGE = "usage_engagement"
    REVENUE_UNSUPPORTED = "revenue_unsupported"
    OTHER = "other"


CATEGORY_LABELS: dict[ClaimCategory, str] = {
    ClaimCategory.RECURRING_PAYING_CUSTOMERS: "Recurring paying customers",
    ClaimCategory.ONE_TIME_PAYING_CUSTOMERS: "One-time paying customers",
    ClaimCategory.PAID_PILOT: "Paid pilot / proof-of-concept",
    ClaimCategory.UNPAID_PILOT: "Unpaid pilot / trial",
    ClaimCategory.SIGNED_CONTRACT: "Signed contract, not yet generating revenue",
    ClaimCategory.PURCHASE_ORDER: "Purchase order / booking / deposit",
    ClaimCategory.LOI_MOU: "Letter of intent / MOU",
    ClaimCategory.PARTNERSHIP: "Partnership without demonstrated revenue",
    ClaimCategory.QUALIFIED_PIPELINE: "Qualified sales pipeline",
    ClaimCategory.UNQUALIFIED_PIPELINE: "Unqualified or stated pipeline",
    ClaimCategory.USERS: "Users / registrations / downloads",
    ClaimCategory.USAGE: "Usage and engagement",
    ClaimCategory.REVENUE_UNSUPPORTED: "Revenue claimed without sufficient detail",
    ClaimCategory.OTHER: "Other traction indicator",
}

SHORT_CATEGORY_LABELS: dict[ClaimCategory, str] = {
    ClaimCategory.RECURRING_PAYING_CUSTOMERS: "Recurring revenue",
    ClaimCategory.ONE_TIME_PAYING_CUSTOMERS: "One-time revenue",
    ClaimCategory.PAID_PILOT: "Paid pilot",
    ClaimCategory.UNPAID_PILOT: "Unpaid pilot/trial",
    ClaimCategory.SIGNED_CONTRACT: "Signed contract",
    ClaimCategory.PURCHASE_ORDER: "PO/booking",
    ClaimCategory.LOI_MOU: "LOI/MOU",
    ClaimCategory.PARTNERSHIP: "Partnership",
    ClaimCategory.QUALIFIED_PIPELINE: "Qualified pipeline",
    ClaimCategory.UNQUALIFIED_PIPELINE: "Stated pipeline",
    ClaimCategory.USERS: "Users/downloads",
    ClaimCategory.USAGE: "Usage/engagement",
    ClaimCategory.REVENUE_UNSUPPORTED: "Unsupported revenue",
    ClaimCategory.OTHER: "Other indicator",
}

LEVEL_NAMES = {
    5: "Strong Commercial Evidence",
    4: "Early Commercial Evidence",
    3: "Validation Evidence",
    2: "Intent Evidence",
    1: "Interest Evidence",
    0: "Unsupported",
}


class Confidence(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class IssueStatus(str, Enum):
    RED_FLAG = "RED FLAG"
    VERIFY = "VERIFY"
    CLEAR = "CLEAR"


class CommercialStage(str, Enum):
    INTEREST = "Interest"
    VALIDATION = "Validation"
    PILOT = "Pilot"
    EARLY_REVENUE = "Early Revenue"
    REPEATABLE_REVENUE = "Repeatable Revenue"
    SCALING_REVENUE = "Scaling Revenue"


class Conclusion(str, Enum):
    SUBSTANTIATED = "TRACTION SUBSTANTIATED"
    MOSTLY_SUBSTANTIATED = "TRACTION MOSTLY SUBSTANTIATED"
    REQUIRES_VERIFICATION = "TRACTION REQUIRES VERIFICATION"
    OVERSTATED = "TRACTION APPEARS OVERSTATED"
    INSUFFICIENT = "INSUFFICIENT EVIDENCE"


PayingDemand = Literal["YES", "NO", "REQUIRES VERIFICATION"]
PeriodBasis = Literal["point_in_time", "period", "cumulative", "run_rate", "not_disclosed"]


class SourceRef(BaseModel):
    slide: int
    excerpt: str
    in_notes: bool = False


class DataPoint(BaseModel):
    """A company-profile value with provenance, or NOT DISCLOSED."""

    value: str = NOT_DISCLOSED
    slides: list[int] = Field(default_factory=list)
    excerpt: str | None = None

    @property
    def provided(self) -> bool:
        return self.value not in (NOT_DISCLOSED, REQUIRES_VERIFICATION)


class CompanyProfile(BaseModel):
    name: DataPoint = Field(default_factory=DataPoint)
    sector: DataPoint = Field(default_factory=DataPoint)
    stage: DataPoint = Field(default_factory=DataPoint)
    raise_amount: DataPoint = Field(default_factory=DataPoint)
    business_model: DataPoint = Field(default_factory=DataPoint)


class EvidenceItem(BaseModel):
    """A piece of deck text that states, corroborates, contradicts or contextualizes a claim."""

    slide: int
    excerpt: str
    relation: Literal["stated", "corroborates", "contradicts", "context"] = "stated"
    note: str | None = None
    in_notes: bool = False


class TractionClaim(BaseModel):
    id: str
    claim: str                                   # exact deck text
    slide: int
    slides: list[int]
    slide_title: str = ""
    in_notes: bool = False
    metric: str                                  # machine key, e.g. "arr", "pilots"
    metric_label: str                            # display label, e.g. "ARR"
    value_text: str | None = None                # "$1.2M", "14", "35%"
    value: float | None = None
    unit: Literal["usd", "count", "percent", "multiple", "days", "months"] | None = None
    money_value: float | None = None             # money figure in the claim, if any
    count_value: float | None = None             # count in the claim (stated or named), if any
    currency_assumed: bool = False               # a figure such as "1.2M ARR" with no currency symbol
    time_period: str = NOT_DISCLOSED
    period_basis: PeriodBasis = "not_disclosed"
    counterparties: list[str] = Field(default_factory=list)
    supporting_evidence: list[EvidenceItem] = Field(default_factory=list)
    category: ClaimCategory
    category_label: str
    evidence_level: int = Field(ge=0, le=5)
    evidence_level_name: str
    paying_demand: PayingDemand
    misleading_terminology: bool = False
    terminology_note: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    diligence_question: str
    confidence: Confidence
    assumptions: list[str] = Field(default_factory=list)
    classification_basis: str = ""              # which textual signal drove the classification
    source: Literal["rules", "llm", "rules+llm"] = "rules"
    materiality: float = 0.0


class SupportingMetric(BaseModel):
    """Commercial context that is not itself a demand claim: pricing, CAC, sales cycle, conversion, channels, concentration."""

    key: str
    label: str
    value_text: str | None = None
    value: float | None = None
    slide: int
    excerpt: str
    in_notes: bool = False


class SeriesPoint(BaseModel):
    period: str
    value: float
    is_forecast: bool = False
    display: str = ""


class TimeSeries(BaseModel):
    """A metric reported over several periods in a table or chart (used for growth and forecast-blending checks)."""

    label: str
    slide: int
    points: list[SeriesPoint]
    labeled_forecast: bool = False


class ForecastItem(BaseModel):
    """Forward-looking statement. Never used as evidence of traction."""

    slide: int
    excerpt: str
    metric: str | None = None
    value_text: str | None = None


class NamedCounterparty(BaseModel):
    name: str
    relationships: list[str]                     # e.g. ["customer (payment not stated)", "pilot"]
    slides: list[int]
    conflicting: bool = False


class CountFact(BaseModel):
    label: str
    value: float
    period: str = NOT_DISCLOSED
    slide: int
    excerpt: str
    payment_linked: bool = False


class CustomerEvidence(BaseModel):
    customer_counts: list[CountFact] = Field(default_factory=list)
    paying_customer_count: int | None = None
    paying_customer_basis: str = NOT_DISCLOSED
    named_counterparties: list[NamedCounterparty] = Field(default_factory=list)
    logo_slides: list[int] = Field(default_factory=list)
    testimonials: list[SourceRef] = Field(default_factory=list)
    concentration: str = NOT_DISCLOSED
    concentration_slides: list[int] = Field(default_factory=list)


class RevenueFigure(BaseModel):
    kind: Literal["revenue", "arr", "mrr", "bookings", "gmv", "contracted", "pilot_revenue"]
    value: float
    value_text: str
    period: str = NOT_DISCLOSED
    period_basis: PeriodBasis = "not_disclosed"
    slide: int
    excerpt: str
    claim_id: str | None = None


class RevenueQualityItem(BaseModel):
    attribute: str
    status: Literal["DISCLOSED", "NOT DISCLOSED", "REQUIRES VERIFICATION"]
    detail: str
    slides: list[int] = Field(default_factory=list)


class Reconciliation(BaseModel):
    description: str
    claimed: str
    implied: str
    ratio: float | None = None
    status: IssueStatus
    assumptions: list[str] = Field(default_factory=list)
    slides: list[int] = Field(default_factory=list)


class RevenueEvidence(BaseModel):
    revenue_claimed: bool = False
    figures: list[RevenueFigure] = Field(default_factory=list)
    quality_tests: list[RevenueQualityItem] = Field(default_factory=list)
    reconciliations: list[Reconciliation] = Field(default_factory=list)
    annualized_revenue: float | None = None
    annualized_basis: str = NOT_DISCLOSED
    implied_acv: str = NOT_DISCLOSED


class FunnelStage(BaseModel):
    name: str
    count: float | None = None
    display: str = "Not disclosed"
    basis: Literal["stated", "named", "not_disclosed"] = "not_disclosed"
    slides: list[int] = Field(default_factory=list)
    conversion_from_previous: str = "Not disclosed"


class CommercialFunnel(BaseModel):
    stages: list[FunnelStage] = Field(default_factory=list)
    stated_conversion_rates: list[SourceRef] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @property
    def disclosed_stage_count(self) -> int:
        return sum(1 for s in self.stages if s.count is not None)


class VanityAssessment(BaseModel):
    claim_id: str
    metric: str
    claimed: str
    slide: int
    strength: Literal["WEAK", "MODERATE", "STRONG"]
    reason: str


class ConsistencyIssue(BaseModel):
    id: str
    status: IssueStatus
    check: str                                   # e.g. "Pilots presented as customers"
    title: str
    detail: str
    slides: list[int] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    question: str | None = None


class ScoreComponent(BaseModel):
    key: str
    name: str
    score: int
    max_score: int
    evidence: list[str] = Field(default_factory=list)
    reasoning: str


class TractionScore(BaseModel):
    total: int = Field(ge=0, le=100)
    components: list[ScoreComponent]
    stage: CommercialStage
    stage_rationale: str


class DiligenceQuestion(BaseModel):
    rank: int
    question: str
    rationale: str
    evidence_requested: list[str] = Field(default_factory=list)
    slides: list[int] = Field(default_factory=list)
    related_ids: list[str] = Field(default_factory=list)
    priority: float = 0.0


class EvidenceBucket(BaseModel):
    key: str
    label: str
    levels: list[int]
    summary: str
    claim_ids: list[str] = Field(default_factory=list)


class FinalAssessment(BaseModel):
    conclusion: Conclusion
    rationale: str
    bottom_line: str
    headline_claim_ids: list[str] = Field(default_factory=list)
    evidence_shows: list[EvidenceBucket] = Field(default_factory=list)
    key_findings: list[str] = Field(default_factory=list)
    priority_issue_ids: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)   # evidence that holds up (not implicated in any red flag)


class EngineInfo(BaseModel):
    name: Literal["rules", "llm"]
    model: str | None = None
    notes: list[str] = Field(default_factory=list)


class SourceDocument(BaseModel):
    filename: str
    file_type: str
    sha256: str
    slide_count: int
    text_slide_count: int
    image_only_slides: list[int] = Field(default_factory=list)
    ocr_slides: list[int] = Field(default_factory=list)
    extraction_warnings: list[str] = Field(default_factory=list)


class QCCheck(BaseModel):
    name: str
    passed: bool
    details: str


class TractionAnalysis(BaseModel):
    generated_at: datetime
    analysis_date: str
    engine: EngineInfo
    document: SourceDocument
    company: CompanyProfile
    claims: list[TractionClaim]
    supporting_metrics: list[SupportingMetric] = Field(default_factory=list)
    forecasts: list[ForecastItem] = Field(default_factory=list)
    time_series: list[TimeSeries] = Field(default_factory=list)
    customer_evidence: CustomerEvidence
    revenue_evidence: RevenueEvidence
    funnel: CommercialFunnel
    vanity_metrics: list[VanityAssessment] = Field(default_factory=list)
    consistency_issues: list[ConsistencyIssue] = Field(default_factory=list)
    score: TractionScore
    diligence_questions: list[DiligenceQuestion]
    assessment: FinalAssessment
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    quality_control: list[QCCheck] = Field(default_factory=list)

    def claim(self, claim_id: str) -> TractionClaim | None:
        return next((c for c in self.claims if c.id == claim_id), None)

    def issue(self, issue_id: str) -> ConsistencyIssue | None:
        return next((i for i in self.consistency_issues if i.id == issue_id), None)
