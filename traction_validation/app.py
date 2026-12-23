"""Web application (FastAPI): upload a deck, receive the one-page Traction Validation Review PDF and structured JSON.

    uvicorn traction_validation.app:app --host 127.0.0.1 --port 8060

Uploaded decks are streamed to a private temporary file, validated by extension and content, analyzed and
deleted immediately afterwards (unless TV_KEEP_UPLOADS=true). Reports live under random, unguessable ids and
are purged after TV_REPORT_RETENTION_MINUTES. Set TV_APP_PASSWORD to require HTTP Basic authentication on
every route except /health and the public icons.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import tempfile
import time
import uuid
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from traction_validation import __version__
from traction_validation.analysis.profile import company_display_name
from traction_validation.config import Settings, get_settings
from traction_validation.extractors.base import ExtractionError
from traction_validation.models.schemas import IssueStatus, TractionAnalysis
from traction_validation.pipeline import PipelineError, analyze_file
from traction_validation.reports.pdf_generator import LayoutError
from traction_validation.upload import SUPPORTED_EXTENSIONS, UploadValidationError, safe_filename
from traction_validation.utils.logging_setup import configure_logging, get_logger

settings: Settings = get_settings()
configure_logging(settings.log_level, settings.log_file)
log = get_logger("web")
app = FastAPI(title="Traction Validation Review", version=__version__, docs_url=None, redoc_url=None)
security = HTTPBasic(auto_error=False)
_jobs = asyncio.Semaphore(max(1, settings.web_max_concurrent_jobs))
REPORT_ID_LENGTH = 32
WEB_DIR = Path(__file__).resolve().parent / "web"
PUBLIC_DIR = WEB_DIR / "public"
CONFIG_TOKEN = "__TV_CONFIG__"
SECURITY_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                    "X-Frame-Options": "DENY"}


def require_auth(credentials: HTTPBasicCredentials | None = Depends(security)) -> None:
    password = settings.app_password
    if not password:
        return
    if credentials is None or not secrets.compare_digest(credentials.password.encode(), password.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required",
                            headers={"WWW-Authenticate": "Basic"})


def reports_dir() -> Path:
    directory = settings.output_dir / "web"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def purge_old_reports() -> None:
    cutoff = time.time() - settings.report_retention_minutes * 60
    for child in reports_dir().iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            continue


async def save_upload(upload: UploadFile) -> Path:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(upload.filename or "").suffix.lower()
    handle, name = tempfile.mkstemp(prefix="deck_", suffix=suffix if suffix in SUPPORTED_EXTENSIONS else "", dir=settings.upload_dir)
    limit = settings.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with os.fdopen(handle, "wb") as out:
            while chunk := await upload.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    raise UploadValidationError(f"File exceeds the {settings.max_upload_mb} MB upload limit.")
                out.write(chunk)
    except Exception:
        Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


def page_config() -> dict:
    engine = settings.resolved_engine()
    return {"maxMb": settings.max_upload_mb, "extensions": [".pdf", ".pptx", ".ppt"], "engine": engine,
            "model": settings.llm_model if engine == "llm" else None, "retentionMinutes": settings.report_retention_minutes,
            "emailEnabled": settings.email_enabled(), "emailTo": list(settings.email_to) if settings.email_enabled() else []}


def render_index() -> str:
    template = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    return template.replace(CONFIG_TOKEN, json.dumps(page_config()).replace("<", "\\u003c"))


# Public, non-sensitive assets are served without authentication: browsers fetch icons without Basic-auth credentials.
app.mount("/public", StaticFiles(directory=PUBLIC_DIR), name="public")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "favicon.ico", media_type="image/x-icon", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "engine": settings.resolved_engine(), "version": __version__}


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_auth)])
def index() -> HTMLResponse:
    return HTMLResponse(render_index(), headers=SECURITY_HEADERS)


def summarize(analysis: TractionAnalysis, report_id: str, base: str) -> dict:
    company = analysis.company
    issues = [analysis.issue(i) for i in analysis.assessment.priority_issue_ids]
    return {
        "report_id": report_id,
        "company": company_display_name(company, analysis.document.filename),
        "sector": company.sector.value if company.sector.provided else None,
        "stage": company.stage.value if company.stage.provided else None,
        "raise": company.raise_amount.value if company.raise_amount.provided else None,
        "score": analysis.score.total,
        "commercial_stage": analysis.score.stage.value,
        "conclusion": analysis.assessment.conclusion.value,
        "conclusion_key": analysis.assessment.conclusion.name,
        "rationale": analysis.assessment.rationale,
        "bottom_line": analysis.assessment.bottom_line,
        "strengths": analysis.assessment.strengths,
        "components": [{"name": c.name, "score": c.score, "max": c.max_score} for c in analysis.score.components],
        "claims": len(analysis.claims),
        "evidence_levels": {str(level): sum(1 for c in analysis.claims if c.evidence_level == level) for level in range(5, -1, -1)},
        "issues": [{"status": i.status.value, "title": i.title, "slides": i.slides} for i in issues if i],
        "red_flags": sum(1 for i in analysis.consistency_issues if i.status == IssueStatus.RED_FLAG),
        "questions": [q.question for q in analysis.diligence_questions],
        "quality_control": [{"check": c.name, "passed": c.passed} for c in analysis.quality_control],
        "engine": {"name": analysis.engine.name, "model": analysis.engine.model},
        "warnings": analysis.warnings,
        "pdf_url": f"{base}/reports/{report_id}/pdf",
        "json_url": f"{base}/reports/{report_id}/json",
    }


@app.post("/analyze", dependencies=[Depends(require_auth)])
async def analyze(request: Request, deck: UploadFile = File(...), format: str = Query("json", pattern="^(json|pdf)$")):
    purge_old_reports()
    original = safe_filename(deck.filename or "deck")
    temp_path: Path | None = None
    try:
        temp_path = await save_upload(deck)
        report_id = uuid.uuid4().hex
        out_dir = reports_dir() / report_id
        async with _jobs:
            result = await run_in_threadpool(analyze_file, temp_path, original, settings, out_dir, date.today())
    except UploadValidationError as exc:
        message = str(exc).lower()
        code = 413 if "limit" in message else 415 if "extension" in message or "content" in message else 400
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except ExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (PipelineError, LayoutError) as exc:
        log.warning("Analysis failed for upload: %s", exc)
        raise HTTPException(status_code=500, detail=f"Analysis failed: {exc}") from exc
    except Exception as exc:
        log.exception("Unexpected failure while analyzing an upload")
        raise HTTPException(status_code=500, detail="Unexpected error while analyzing the deck.") from exc
    finally:
        await deck.close()
        if temp_path is not None and not settings.keep_uploads:
            temp_path.unlink(missing_ok=True)

    if format == "pdf":
        return FileResponse(result.pdf_path, media_type="application/pdf", filename=result.pdf_path.name)
    summary = summarize(result.analysis, report_id, str(request.base_url).rstrip("/"))
    summary["email"] = result.email.as_dict() if result.email else {"sent": False, "detail": "Email notifications are disabled."}
    return JSONResponse(summary, headers=SECURITY_HEADERS)


def _report_file(report_id: str, suffix: str) -> Path:
    if len(report_id) != REPORT_ID_LENGTH or not all(c in "0123456789abcdef" for c in report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    directory = reports_dir() / report_id
    match = next(directory.glob(f"*.{suffix}"), None) if directory.is_dir() else None
    if match is None:
        raise HTTPException(status_code=404, detail="Report not found or expired")
    return match


@app.get("/reports/{report_id}/pdf", dependencies=[Depends(require_auth)])
def report_pdf(report_id: str) -> FileResponse:
    path = _report_file(report_id, "pdf")
    return FileResponse(path, media_type="application/pdf", filename=path.name)


@app.get("/reports/{report_id}/json", dependencies=[Depends(require_auth)])
def report_json(report_id: str) -> FileResponse:
    path = _report_file(report_id, "json")
    return FileResponse(path, media_type="application/json", filename=path.name)
