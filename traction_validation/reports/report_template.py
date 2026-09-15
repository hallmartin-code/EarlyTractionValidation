"""Blank structural template for the Traction Validation Review report.

Defines the document's skeleton (every section, row, column and field, and the shape of each value) with no
company, deck or analysis data in it. The companion specification is ``templates/REPORT_TEMPLATE.md``.

The template is drawn by ``pdf_generator.generate_pdf``, the same function that draws real reports, so it
cannot describe a layout the application does not produce. Tests assert that the template and a live report
share the same sections, columns and fixed text.

Placeholder conventions
-----------------------
``[UPPER CASE IN BRACKETS]``  text supplied by the analysis
``XX``                         Traction Credibility Score, 0-100
``NN``                         score component, 0 to the component maximum
``N``                          a count
``$X.XM``                      a currency amount, scaled and abbreviated ($450K, $1.2M)
``S#``                         slide reference(s) of the supporting deck statement
``L#``                         evidence level, L0-L5
Every list and table is shown at its maximum extent (5 claims, 6 evidence levels, 7 breakdown rows,
5 findings, 5 flags, 5 questions).

    python -m traction_validation.cli template          # writes templates/traction_validation_TEMPLATE.pdf
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from traction_validation.analysis.assessment import BUCKETS
from traction_validation.analysis.scoring import COMPONENTS
from traction_validation.config import PROJECT_DIR, Settings, get_settings
from traction_validation.models.schemas import (ClaimCategory, CommercialFunnel, CommercialStage, CompanyProfile, Conclusion, Confidence,
                                                ConsistencyIssue, CustomerEvidence, DataPoint, DiligenceQuestion, EngineInfo, EvidenceBucket,
                                                FinalAssessment, IssueStatus, RevenueEvidence, ScoreComponent, SourceDocument,
                                                TractionAnalysis, TractionClaim, TractionScore)
from traction_validation.reports.pdf_generator import BUDGETS, RenderResult, TemplateSlots, generate_pdf

DEFAULT_TEMPLATE_PATH = PROJECT_DIR / "templates" / "traction_validation_TEMPLATE.pdf"
COMPANY = "[COMPANY NAME]"
MAX = BUDGETS[0]

SLOTS = TemplateSlots(
    company=COMPANY,
    score="XX",
    conclusion="[CONCLUSION]",
    stage="[COMMERCIAL STAGE]",
    component_score="NN",
    slide="S#",
    slide_count="N",
    engine="[ENGINE]",
    level="L#",
    category="[CATEGORY]",
    overstated="[Overstated wording]",
    evidence="[OVERSTATEMENT NOTE] · [CORROBORATION] · [PERIOD] · [NAMED] · [ASSUMPTION]",
    confidence="[CONFIDENCE]",
    status="[RED FLAG | VERIFY]",
    compiled_on="[MONTH D, YYYY]",
)

RATIONALE = "[RATIONALE — STRONGEST EVIDENCE AND LEVEL · WHY THIS CONCLUSION · SCORE AND COMMERCIAL STAGE]"
CLAIM = "[EXACT CLAIM WORDING]"
BUCKET_SUMMARIES = {
    "paying": "[VALUE] [METRIC] (S#)",
    "commitments": "[VALUE] [METRIC] (S#)",
    "validation": "[VALUE] [METRIC] (S#)",
    "intent": "[VALUE] [METRIC] (S#)",
    "interest": "[VALUE] [METRIC] (S#)",
    "unsupported": "N claim(s): [CLAIM] (S#)",
}
FINDINGS = [
    "[FINDING 1 — PAYING DEMAND]",
    "[FINDING 2 — OVERSTATED HEADLINE CLAIMS]",
    "[FINDING 3 — REVENUE RECONCILIATION / QUALITY]",
    "[FINDING 4 — RETENTION / REPEAT BEHAVIOR]",
    "[FINDING 5 — NON-REVENUE INDICATORS]",
]
ISSUE_TITLE = "[ISSUE — CHECK AND FIGURES]"
QUESTION = "[QUESTION {n} — CONCRETE EVIDENCE REQUEST FOR THE NEXT-HIGHEST-PRIORITY RED FLAG, VERIFY ITEM OR HEADLINE CLAIM]"
BOTTOM_LINE = ("[BOTTOM LINE — GENUINE COMMERCIAL TRACTION DEMONSTRATED · WHAT IS OVERSTATED OR UNPROVEN · "
               "EVIDENCE REQUIRED BEFORE RELYING ON THE TRACTION STORY]")


def _claim(n: int) -> TractionClaim:
    return TractionClaim(
        id=f"C{n:02d}", claim=CLAIM, slide=1, slides=[1], metric=f"template_{n}", metric_label="[METRIC]", value_text="[VALUE]",
        category=ClaimCategory.OTHER, category_label="[CATEGORY]", evidence_level=0, evidence_level_name="[LEVEL NAME]",
        paying_demand="REQUIRES VERIFICATION", misleading_terminology=True, terminology_note="[TERMINOLOGY NOTE]",
        diligence_question="[CLAIM-LEVEL DILIGENCE QUESTION]", confidence=Confidence.LOW, materiality=float(100 - n))


def build_template_analysis() -> TractionAnalysis:
    """A structurally complete analysis whose every text slot is a placeholder."""
    claims = [_claim(n) for n in range(1, MAX.rows + 1)]
    issues = [ConsistencyIssue(id=f"I{n:02d}", status=IssueStatus.RED_FLAG, check="[CHECK]", title=ISSUE_TITLE, detail="[DETAIL]", slides=[1],
                               question="[ISSUE QUESTION]") for n in range(1, MAX.flags + 1)]
    return TractionAnalysis(
        generated_at=datetime(2000, 1, 1), analysis_date="[YYYY-MM-DD]", engine=EngineInfo(name="rules"),
        document=SourceDocument(filename="[DECK FILE NAME]", file_type="[TYPE]", sha256="", slide_count=0, text_slide_count=0),
        company=CompanyProfile(name=DataPoint(value=COMPANY), sector=DataPoint(value="[SECTOR]", excerpt="(keyword inference)"),
                               stage=DataPoint(value="[STAGE]"), raise_amount=DataPoint(value="$X.XM ([INSTRUMENT])"),
                               business_model=DataPoint(value="[BUSINESS MODEL]")),
        claims=claims, customer_evidence=CustomerEvidence(), revenue_evidence=RevenueEvidence(), funnel=CommercialFunnel(),
        consistency_issues=issues,
        score=TractionScore(total=0, components=[ScoreComponent(key=key, name=name, score=0, max_score=mx, reasoning="[REASONING]")
                                                 for key, name, mx in COMPONENTS],
                            stage=CommercialStage.INTEREST, stage_rationale="[STAGE RATIONALE]"),
        diligence_questions=[DiligenceQuestion(rank=n, question=QUESTION.format(n=n), rationale="[RATIONALE]") for n in range(1, 6)],
        assessment=FinalAssessment(
            conclusion=Conclusion.INSUFFICIENT, rationale=RATIONALE, bottom_line=BOTTOM_LINE,
            headline_claim_ids=[c.id for c in claims[: MAX.claims]],
            evidence_shows=[EvidenceBucket(key=key, label=label, levels=levels, summary=BUCKET_SUMMARIES[key], claim_ids=["C01"])
                            for key, label, levels in BUCKETS],
            key_findings=FINDINGS[: MAX.findings], priority_issue_ids=[i.id for i in issues]),
    )


def generate_template_pdf(output_path: str | Path = DEFAULT_TEMPLATE_PATH, settings: Settings | None = None) -> RenderResult:
    result = generate_pdf(build_template_analysis(), Path(output_path), settings or get_settings(), template=SLOTS)
    failed = [f"{c.name}: {c.details}" for c in result.checks if not c.passed]
    if failed:
        raise RuntimeError("Template failed layout checks: " + "; ".join(failed))
    return result


__all__ = ["DEFAULT_TEMPLATE_PATH", "SLOTS", "build_template_analysis", "generate_template_pdf"]


if __name__ == "__main__":
    print(f"Template written to {generate_template_pdf().path}")
