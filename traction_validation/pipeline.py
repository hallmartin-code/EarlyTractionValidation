"""End-to-end orchestration.

validate → extract → profile → claims (rules, optionally Claude) → customer & revenue evidence → consistency →
confidence → funnel → vanity test → scoring → questions → assessment → PDF + JSON.
Each stage lives in its own module; this file only wires them together.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from traction_validation.analysis.assessment import build_assessment, headline_claims
from traction_validation.analysis.claims import extract_claims
from traction_validation.analysis.consistency import assign_confidence, run_consistency_checks
from traction_validation.analysis.customers import build_customer_evidence
from traction_validation.analysis.funnel import build_funnel
from traction_validation.analysis.profile import build_company_profile, company_display_name, detect_business_model
from traction_validation.analysis.questions import DeckFlags, build_questions, claim_missing
from traction_validation.analysis.revenue import build_revenue_evidence
from traction_validation.analysis.scoring import score_traction
from traction_validation.analysis.vanity import assess_vanity
from traction_validation.config import Settings
from traction_validation.extractors.base import DeckDocument
from traction_validation.extractors.registry import extract_document
from traction_validation.models.schemas import NOT_DISCLOSED, EngineInfo, SourceDocument, TractionAnalysis
from traction_validation.upload import validate_upload
from traction_validation.utils.logging_setup import get_logger

log = get_logger("pipeline")


class PipelineError(RuntimeError):
    """Analysis could not be completed."""


@dataclass
class PipelineResult:
    analysis: TractionAnalysis
    pdf_path: Path | None
    json_path: Path | None
    email: object | None = None           # EmailResult when email notifications are enabled


def build_analysis(deck: DeckDocument, settings: Settings, today: date | None = None, llm_client: object | None = None) -> TractionAnalysis:
    today = today or date.today()
    started = datetime.now()
    model = detect_business_model(deck)
    profile = build_company_profile(deck, model)
    extraction = extract_claims(deck, model, today)
    engine = EngineInfo(name="rules")
    warnings = list(deck.warnings)

    if settings.resolved_engine() == "llm":
        from traction_validation.analysis.llm_engine import LLMEngineError, enrich_with_llm

        try:
            enrichment = enrich_with_llm(deck, extraction, profile, model, settings, client=llm_client, today=today)
            engine = EngineInfo(name="llm", model=settings.llm_model, notes=enrichment.notes)
        except LLMEngineError as exc:
            if settings.engine == "llm":
                raise PipelineError(str(exc)) from exc
            log.warning("Claude engine unavailable, using rules engine: %s", exc)
            warnings.append(f"Claude engine unavailable ({exc}); deterministic rules engine used.")

    claims = extraction.claims
    supporting = extraction.supporting
    customers = build_customer_evidence(claims, extraction, supporting)
    revenue = build_revenue_evidence(claims, supporting, customers, extraction.time_series, settings.thresholds, extraction.pre_revenue_slides,
                                     deck)
    issues = run_consistency_checks(claims, extraction, customers, revenue, settings.thresholds, today)
    assign_confidence(claims, issues)

    flags = DeckFlags(
        has_paying_count=customers.paying_customer_count is not None,
        has_concentration=customers.concentration != NOT_DISCLOSED,
        has_retention=any(c.metric in {"revenue_retention", "repeat", "churn"} for c in claims),
        has_churn=any(c.metric == "churn" for c in claims),
        has_pricing=any(m.key == "pricing" for m in supporting),
        has_active_users=any(c.metric == "active_users" for c in claims),
        has_conversion=any(m.key == "conversion_rate" for m in supporting),
        has_take_rate=any(re.search(r"take\s+rate|commission", m.excerpt, re.I) for m in supporting),
    )
    for claim in claims:
        claim.missing_information = claim_missing(claim, flags)

    funnel = build_funnel(claims, customers, supporting)
    vanity = assess_vanity(claims, supporting, model)
    score = score_traction(claims, customers, revenue, extraction.time_series, issues, deck)
    headline = headline_claims(claims)
    questions = build_questions(claims, issues, revenue, customers, [c.id for c in headline])
    assessment = build_assessment(claims, customers, revenue, vanity, issues, score, deck, headline, questions)

    assumptions = [
        f"Reconciliation tolerance: within ±{settings.thresholds.reconcile_clear:.0%} is CLEAR; beyond ×{1 + settings.thresholds.reconcile_red:.1f} is a RED FLAG.",
        f"Two figures for the same metric and period differing by more than {settings.thresholds.figure_mismatch:.0%} are treated as inconsistent.",
        "Pilots whose payment status is not stated are treated as unpaid; logos and 'customers include' lists are not treated as paying customers.",
    ]
    for claim in claims:
        for assumption in claim.assumptions:
            text = f"{claim.id} (S{claim.slide}): {assumption}"
            if text not in assumptions:
                assumptions.append(text)
    for rec in revenue.reconciliations:
        for assumption in rec.assumptions:
            if assumption not in assumptions:
                assumptions.append(assumption)
    missing = [f"{t.attribute}: {t.detail}" for t in revenue.quality_tests if t.status == "NOT DISCLOSED"]
    if customers.paying_customer_count is None:
        missing.append("Paying customer count: NOT DISCLOSED")
    missing += [f"Funnel stage '{s.name}': Not disclosed" for s in funnel.stages if s.count is None and s.display == "Not disclosed"]

    analysis = TractionAnalysis(
        generated_at=started, analysis_date=today.isoformat(), engine=engine,
        document=SourceDocument(filename=deck.filename, file_type=deck.file_type, sha256=deck.sha256, slide_count=deck.slide_count,
                                text_slide_count=deck.text_slide_count, image_only_slides=deck.image_only_slides,
                                ocr_slides=[s.number for s in deck.slides if s.ocr_used], extraction_warnings=deck.warnings),
        company=profile, claims=claims, supporting_metrics=supporting, forecasts=extraction.forecasts, time_series=extraction.time_series,
        customer_evidence=customers, revenue_evidence=revenue, funnel=funnel, vanity_metrics=vanity, consistency_issues=issues,
        score=score, diligence_questions=questions, assessment=assessment, assumptions=assumptions, missing_information=missing,
        warnings=warnings,
    )
    log.info("Analysis complete for %s: %d claims, score %d, %s, %s", deck.filename, len(claims), score.total, score.stage.value,
             assessment.conclusion.value)
    return analysis


def output_stem(analysis: TractionAnalysis) -> str:
    name = company_display_name(analysis.company, analysis.document.filename)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")[:40] or "company"
    return f"{slug}_traction_validation_{analysis.generated_at:%Y%m%d_%H%M%S}"


def write_outputs(analysis: TractionAnalysis, settings: Settings, output_dir: Path | None = None) -> tuple[Path, Path]:
    from traction_validation.reports.pdf_generator import generate_pdf

    directory = Path(output_dir or settings.output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stem = output_stem(analysis)
    pdf_path = directory / f"{stem}.pdf"
    render = generate_pdf(analysis, pdf_path, settings)
    analysis.quality_control = render.checks
    json_path = directory / f"{stem}.json"
    json_path.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    failed = [c for c in render.checks if not c.passed]
    if failed:
        raise PipelineError("Report failed layout checks: " + "; ".join(f"{c.name}: {c.details}" for c in failed))
    return pdf_path, json_path


def analyze_file(path: Path, original_name: str | None, settings: Settings, output_dir: Path | None = None, today: date | None = None,
                 llm_client: object | None = None, send_email: bool = True) -> PipelineResult:
    validated = validate_upload(Path(path), original_name or Path(path).name, settings.max_upload_mb)
    deck = extract_document(validated.path, validated.file_type, settings, validated.original_name)
    analysis = build_analysis(deck, settings, today=today, llm_client=llm_client)
    pdf_path, json_path = write_outputs(analysis, settings, output_dir)
    result = PipelineResult(analysis=analysis, pdf_path=pdf_path, json_path=json_path)
    if send_email and settings.email_enabled():
        try:
            from traction_validation.notifications.email_notifier import send_analysis_email

            result.email = send_analysis_email(analysis, pdf_path, json_path, settings, source_filename=validated.original_name)
        except Exception as exc:  # an email problem must never fail a finished analysis
            log.exception("Report email could not be sent")
            result.email = EmailStatus(sent=False, detail=f"Email not sent ({type(exc).__name__}: {exc}).",
                                       recipients=list(settings.email_to))
    return result


@dataclass
class EmailStatus:
    """Fallback email outcome when the notifier itself could not run (same shape as EmailResult)."""

    sent: bool
    detail: str
    email_id: str | None = None
    recipients: list[str] | None = None

    def as_dict(self) -> dict:
        return {"sent": self.sent, "detail": self.detail, "email_id": self.email_id, "recipients": self.recipients or []}


__all__ = ["PipelineError", "PipelineResult", "analyze_file", "build_analysis", "write_outputs"]
