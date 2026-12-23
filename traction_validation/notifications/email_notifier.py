"""Emails every finished Traction Validation Review via Resend.

Each email carries an HTML summary of the analysis (score, conclusion, commercial stage, rationale, claims,
evidence by level, red flags, investor questions, key findings, score components, bottom line, quality
control), a plain-text alternative, and the one-page PDF and structured JSON as attachments.

Sending is never fatal: the report already exists and the user is waiting on it, so every failure is
returned as an ``EmailResult`` with an actionable, key-free message.

Environment
-----------
RESEND_API_KEY          enables sending (read at send time; never stored or logged)
TV_EMAIL_ENABLED        auto (default: send when RESEND_API_KEY is set) | true | false
TV_EMAIL_TO             recipients, comma-separated. Default Info@tencapital.group
TV_EMAIL_FROM           sender on a domain verified at resend.com/domains
TV_EMAIL_CC             optional, comma-separated
TV_EMAIL_ATTACH_JSON    attach the structured JSON (default true)
"""

from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Callable

import httpx

from traction_validation.analysis.profile import company_display_name
from traction_validation.config import Settings
from traction_validation.models.schemas import Conclusion, IssueStatus, NOT_DISCLOSED, TractionAnalysis
from traction_validation.utils.logging_setup import get_logger
from traction_validation.utils.text import shorten, slide_ref

log = get_logger("email")

RESEND_ENDPOINT = "https://api.resend.com/emails"
MAX_ATTACHMENTS_BYTES = 30 * 1024 * 1024       # Resend caps a request at 40 MB
MAX_ATTEMPTS = 3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

NAVY, TEAL, INK, MUTED, RULE, LIGHT = "#0B1526", "#1B7F7C", "#1F2A37", "#5C6E86", "#D5DCE5", "#F3F5F8"
CONCLUSION_COLORS = {Conclusion.SUBSTANTIATED: "#1E6E4E", Conclusion.MOSTLY_SUBSTANTIATED: "#1B7F7C",
                     Conclusion.REQUIRES_VERIFICATION: "#A15C07", Conclusion.OVERSTATED: "#B42318", Conclusion.INSUFFICIENT: "#4B5563"}
LEVEL_COLORS = {5: "#1E6E4E", 4: "#2F7F74", 3: "#3F6792", 2: "#8A6A2F", 1: "#7C8796", 0: "#B42318"}
STATUS_COLORS = {IssueStatus.RED_FLAG: "#B42318", IssueStatus.VERIFY: "#A15C07", IssueStatus.CLEAR: "#1E6E4E"}
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Open Sans',Arial,sans-serif"


@dataclass
class EmailResult:
    sent: bool
    detail: str
    email_id: str | None = None
    recipients: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"sent": self.sent, "detail": self.detail, "email_id": self.email_id, "recipients": self.recipients}


class EmailError(RuntimeError):
    """A send was attempted and failed (message is safe to show and log)."""


def _redact(text: str, key: str | None) -> str:
    text = text or ""
    if key:
        text = text.replace(key, "re_***")
    return re.sub(r"re_[A-Za-z0-9_]{8,}", "re_***", text)


def company_name(analysis: TractionAnalysis) -> str:
    return company_display_name(analysis.company, analysis.document.filename)


def build_subject(analysis: TractionAnalysis) -> str:
    return (f"Traction Validation Review — {company_name(analysis)}: {analysis.score.total}/100 "
            f"{analysis.assessment.conclusion.value}")


# --- HTML body ---------------------------------------------------------------------------------------------

def _section(title: str) -> str:
    return (f'<div style="margin:22px 0 8px;padding-bottom:4px;border-bottom:2px solid {NAVY};font-size:12px;'
            f'font-weight:bold;letter-spacing:.06em;color:{NAVY};">{escape(title.upper())}</div>')


def _pill(text: str, color: str) -> str:
    return (f'<span style="display:inline-block;padding:3px 9px;border-radius:10px;background:{color};color:#FFFFFF;'
            f'font-size:10px;font-weight:bold;letter-spacing:.04em;white-space:nowrap;">{escape(text)}</span>')


def _meta(analysis: TractionAnalysis) -> str:
    c = analysis.company
    parts = [f"{label}: {escape(point.value) if point.provided else NOT_DISCLOSED}"
             for label, point in (("Sector", c.sector), ("Stage", c.stage), ("Raise", c.raise_amount))]
    return " &nbsp;|&nbsp; ".join(parts)


def build_html(analysis: TractionAnalysis, source_filename: str) -> str:
    a = analysis
    conclusion = a.assessment.conclusion
    engine = a.engine.name + (f" ({a.engine.model})" if a.engine.model else "")
    cell = f"border-bottom:1px solid {RULE};vertical-align:top;"

    claims = "".join(
        f'<li style="margin:0 0 6px;font-size:12px;line-height:1.5;color:{INK};">&ldquo;{escape(shorten(c.claim, 220))}&rdquo; '
        f'<span style="color:{MUTED};">S{c.slide} · L{c.evidence_level} {escape(c.category_label)} · {escape(c.confidence.value)} confidence'
        f'{" · overstated wording" if c.misleading_terminology else ""}</span></li>'
        for c in (a.claim(cid) for cid in a.assessment.headline_claim_ids) if c
    ) or f'<li style="font-size:12px;color:{MUTED};">No identifiable traction claims were found.</li>'

    evidence = "".join(
        f'<tr><td style="padding:6px 8px 6px 0;{cell}width:34px;">{_pill(f"L{b.levels[0]}", LEVEL_COLORS[b.levels[0]])}</td>'
        f'<td style="padding:6px 0;{cell}font-size:12px;line-height:1.5;color:{INK};"><b>{escape(b.label)}:</b> {escape(b.summary)}</td></tr>'
        for b in a.assessment.evidence_shows if b.claim_ids or b.key == "paying"
    )

    issues = [a.issue(i) for i in a.assessment.priority_issue_ids]
    flags = "".join(
        f'<tr><td style="padding:6px 8px 6px 0;{cell}width:78px;">{_pill(i.status.value, STATUS_COLORS[i.status])}</td>'
        f'<td style="padding:6px 0;{cell}font-size:12px;line-height:1.5;color:{INK};"><b>{escape(i.title)}</b> '
        f'<span style="color:{MUTED};">{slide_ref(i.slides)}</span><br><span style="color:{MUTED};">{escape(shorten(i.detail, 260))}</span></td></tr>'
        for i in issues if i
    ) or f'<tr><td style="font-size:12px;color:{MUTED};">No red flags or verification items identified.</td></tr>'

    questions = "".join(f'<li style="margin:0 0 6px;font-size:12px;line-height:1.5;color:{INK};">{escape(q.question)}</li>'
                        for q in a.diligence_questions)
    strengths = "".join(f'<li style="margin:0 0 6px;font-size:12px;line-height:1.5;color:{INK};">{escape(s)}</li>'
                        for s in a.assessment.strengths) or f'<li style="font-size:12px;color:{MUTED};">None established by the deck.</li>'
    findings = "".join(f'<li style="margin:0 0 6px;font-size:12px;line-height:1.5;color:{INK};">{escape(f)}</li>'
                       for f in a.assessment.key_findings)

    def bar(score: int, maximum: int) -> str:
        ratio = score / maximum if maximum else 0
        color = "#B42318" if ratio < 0.34 else "#A15C07" if ratio < 0.67 else "#1E6E4E"
        return (f'<div style="background:{LIGHT};border-radius:3px;height:6px;width:110px;">'
                f'<div style="background:{color};border-radius:3px;height:6px;width:{max(2, int(110 * ratio))}px;"></div></div>')

    scores = "".join(
        f'<tr><td style="padding:5px 0;{cell}font-size:12px;color:{INK};">{escape(s.name)}'
        f'<div style="font-size:10px;color:{MUTED};">{escape(shorten(s.reasoning, 110))}</div></td>'
        f'<td style="padding:5px 0;{cell}width:120px;">{bar(s.score, s.max_score)}</td>'
        f'<td style="padding:5px 0;{cell}font-size:12px;text-align:right;width:50px;"><b>{s.score}</b>/{s.max_score}</td></tr>'
        for s in a.score.components
    )

    failed = [c.name for c in a.quality_control if not c.passed]
    qc = (f"All {len(a.quality_control)} PDF quality-control checks passed." if not failed
          else "Quality-control issues: " + escape("; ".join(failed)))
    warnings = "".join(f"<br>Warning: {escape(w)}" for w in a.warnings)

    return f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#EEF1F5;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#EEF1F5;padding:24px 12px;">
<tr><td align="center">
<table role="presentation" width="660" cellpadding="0" cellspacing="0"
       style="max-width:660px;background:#FFFFFF;border:1px solid {RULE};border-radius:8px;overflow:hidden;font-family:{FONT};">
  <tr><td style="background:{NAVY};padding:18px 24px;">
    <div style="color:#7FD3CF;font-size:11px;font-weight:bold;letter-spacing:.08em;">TRACTION VALIDATION REVIEW · TEN CAPITAL NETWORK</div>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
      <td style="vertical-align:bottom;">
        <div style="color:#FFFFFF;font-size:22px;font-weight:bold;margin-top:6px;">{escape(company_name(a))}</div>
        <div style="color:#DCE4EE;font-size:12px;margin-top:4px;">{_meta(a)}</div>
      </td>
      <td style="vertical-align:bottom;text-align:right;white-space:nowrap;">
        <span style="color:#FFFFFF;font-size:34px;font-weight:bold;">{a.score.total}</span>
        <span style="color:#AFC0D3;font-size:13px;">/100</span>
        <div style="color:#7FD3CF;font-size:10px;font-weight:bold;letter-spacing:.06em;">TRACTION CREDIBILITY</div>
      </td></tr></table>
  </td></tr>
  <tr><td style="padding:16px 24px 0;">
    {_pill(conclusion.value, CONCLUSION_COLORS[conclusion])}
    <span style="font-size:12px;color:{MUTED};margin-left:8px;">Commercial stage: <b>{escape(a.score.stage.value)}</b></span>
    <div style="font-size:11px;color:{MUTED};margin-top:6px;">
      {a.generated_at:%B %d, %Y %H:%M} · Source: {escape(source_filename)} ({a.document.slide_count} slides) · Engine: {escape(engine)}
    </div>
    <div style="font-size:13px;line-height:1.6;color:{INK};margin-top:12px;">{escape(a.assessment.rationale)}</div>
  </td></tr>
  <tr><td style="padding:0 24px 24px;">
    {_section("Bottom line")}
    <div style="font-size:13px;line-height:1.6;color:{INK};background:{LIGHT};border-left:3px solid {CONCLUSION_COLORS[conclusion]};padding:10px 12px;">
      {escape(a.assessment.bottom_line)}</div>
    {_section("What the company claims")}
    <ol style="margin:0;padding-left:18px;">{claims}</ol>
    {_section("What the evidence shows")}
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">{evidence}</table>
    {_section("Strengths")}
    <ul style="margin:0;padding-left:18px;">{strengths}</ul>
    {_section("Red flags / verification items")}
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">{flags}</table>
    {_section("Investor questions")}
    <ol style="margin:0;padding-left:18px;">{questions}</ol>
    {_section("Key findings")}
    <ul style="margin:0;padding-left:18px;">{findings}</ul>
    {_section("Traction credibility score")}
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">{scores}
      <tr><td style="padding:7px 0;font-size:12px;font-weight:bold;color:{NAVY};">Traction Credibility Score</td><td></td>
      <td style="padding:7px 0;font-size:12px;text-align:right;"><b>{a.score.total}</b>/100</td></tr></table>
    <div style="margin-top:18px;font-size:11px;color:{MUTED};">{qc}{warnings}</div>
  </td></tr>
  <tr><td style="background:#F7F9FB;border-top:1px solid {RULE};padding:14px 24px;font-size:11px;line-height:1.6;color:{MUTED};">
    The one-page PDF report and the structured JSON analysis are attached.<br>
    Generated automatically by the TEN Capital Traction Validation Review. Decision support only; not investment advice.<br>
    <b>Confidential – for recipients only.</b>
  </td></tr>
</table>
</td></tr></table>
</body></html>"""


def build_text(analysis: TractionAnalysis, source_filename: str) -> str:
    a = analysis
    lines = [f"TRACTION VALIDATION REVIEW — {company_name(a)}",
             f"Score: {a.score.total}/100 — {a.assessment.conclusion.value} (commercial stage: {a.score.stage.value})",
             f"Source: {source_filename} · {a.generated_at:%B %d, %Y %H:%M}", "", a.assessment.rationale, "",
             "BOTTOM LINE", a.assessment.bottom_line, "", "WHAT THE COMPANY CLAIMS"]
    for cid in a.assessment.headline_claim_ids:
        c = a.claim(cid)
        if c:
            lines.append(f"- \"{c.claim}\" (S{c.slide}) — L{c.evidence_level} {c.category_label}, {c.confidence.value} confidence")
    lines += ["", "WHAT THE EVIDENCE SHOWS"] + [f"- L{b.levels[0]} {b.label}: {b.summary}"
                                                for b in a.assessment.evidence_shows if b.claim_ids or b.key == "paying"]
    lines += ["", "STRENGTHS"] + ([f"- {s}" for s in a.assessment.strengths] or ["- None established by the deck"])
    lines += ["", "RED FLAGS / VERIFICATION ITEMS"]
    issues = [a.issue(i) for i in a.assessment.priority_issue_ids]
    lines += [f"- [{i.status.value}] {i.title} ({slide_ref(i.slides)})" for i in issues if i] or ["- None identified"]
    lines += ["", "INVESTOR QUESTIONS"] + [f"{q.rank}. {q.question}" for q in a.diligence_questions]
    lines += ["", "KEY FINDINGS"] + [f"- {f}" for f in a.assessment.key_findings]
    lines += ["", "TRACTION CREDIBILITY SCORE"] + [f"- {s.name}: {s.score}/{s.max_score}" for s in a.score.components]
    lines += ["", "The one-page PDF and structured JSON are attached.", "Confidential – for recipients only."]
    return "\n".join(lines)


# --- sending ----------------------------------------------------------------------------------------------------

def build_payload(analysis: TractionAnalysis, pdf_path: Path, json_path: Path | None, settings: Settings,
                  source_filename: str) -> dict:
    attachments = [{"filename": pdf_path.name, "content": base64.standard_b64encode(pdf_path.read_bytes()).decode("ascii")}]
    if settings.email_attach_json and json_path is not None and json_path.is_file():
        attachments.append({"filename": json_path.name,
                            "content": base64.standard_b64encode(json_path.read_bytes()).decode("ascii")})
    total = sum(len(item["content"]) * 3 // 4 for item in attachments)
    if total > MAX_ATTACHMENTS_BYTES:
        raise EmailError(f"Attachments total {total / 1048576:.1f} MB; too large to email.")
    payload = {
        "from": settings.email_from,
        "to": list(settings.email_to),
        "subject": build_subject(analysis),
        "html": build_html(analysis, source_filename),
        "text": build_text(analysis, source_filename),
        "attachments": attachments,
        "tags": [{"name": "app", "value": "traction_validation"},
                 {"name": "conclusion", "value": analysis.assessment.conclusion.name.lower()}],
    }
    if settings.email_cc:
        payload["cc"] = list(settings.email_cc)
    return payload


def _explain(response: httpx.Response, settings: Settings, key: str) -> str:
    try:
        detail = response.json().get("message") or response.text
    except ValueError:
        detail = response.text
    detail = _redact((detail or "").strip()[:300], key)
    status = response.status_code
    if status == 401:
        return f"Resend rejected the API key (401). {detail}"
    if status == 403:
        return f"Resend refused sender {settings.email_from!r} (403); its domain must be verified at resend.com/domains. {detail}"
    if status == 422:
        return f"Resend rejected the message (422): check the sender domain and recipient addresses. {detail}"
    if status == 429:
        return f"Resend rate limit reached (429). {detail}"
    return f"Resend returned {status}. {detail}"


def send_analysis_email(analysis: TractionAnalysis, pdf_path: Path, json_path: Path | None, settings: Settings,
                        source_filename: str | None = None, client: httpx.Client | None = None,
                        sleep: Callable[[float], None] = time.sleep) -> EmailResult:
    """Email one finished analysis. Never raises; the outcome is returned and logged."""
    recipients = list(settings.email_to)
    if not settings.email_enabled():
        return EmailResult(sent=False, detail="Email notifications are disabled.", recipients=recipients)
    key = os.environ.get("RESEND_API_KEY", "").strip()
    if not key:
        return EmailResult(sent=False, detail="RESEND_API_KEY is not set; email not sent.", recipients=recipients)
    if not recipients:
        return EmailResult(sent=False, detail="TV_EMAIL_TO is empty; nowhere to send.", recipients=recipients)

    try:
        payload = build_payload(analysis, Path(pdf_path), Path(json_path) if json_path else None, settings,
                                source_filename or analysis.document.filename)
    except (EmailError, OSError) as exc:
        log.warning("Report email not sent: %s", exc)
        return EmailResult(sent=False, detail=str(exc), recipients=recipients)

    headers = {"Authorization": f"Bearer {key}",
               "Idempotency-Key": f"tv-{analysis.document.sha256[:16]}-{analysis.generated_at:%Y%m%d%H%M%S%f}"}
    owns_client = client is None
    client = client or httpx.Client(timeout=settings.email_timeout_seconds)
    detail = "Email not sent."
    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = client.post(RESEND_ENDPOINT, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                detail = _redact(f"Could not reach Resend ({type(exc).__name__}).", key)
            else:
                if response.status_code < 400:
                    try:
                        email_id = response.json().get("id")
                    except ValueError:
                        email_id = None
                    log.info("Report email sent for %s (id=%s)", company_name(analysis), email_id)
                    return EmailResult(sent=True, detail=f"Emailed to {', '.join(recipients)}", email_id=email_id, recipients=recipients)
                detail = _explain(response, settings, key)
                if response.status_code not in RETRYABLE_STATUS:
                    break
            if attempt < MAX_ATTEMPTS:
                sleep(2 ** attempt)
    finally:
        if owns_client:
            client.close()
    log.warning("Report email failed for %s: %s", company_name(analysis), detail)
    return EmailResult(sent=False, detail=detail, recipients=recipients)
