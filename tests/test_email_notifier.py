"""Resend email notifications: payload, gating, errors, retries and pipeline integration (no network)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from traction_validation.config import DEFAULT_EMAIL_TO, get_settings
from traction_validation.notifications import email_notifier as en
from traction_validation.pipeline import analyze_file, write_outputs

from tests.conftest import TODAY, rules_settings

FAKE_KEY = "re_" + "Ab1Cd2Ef3" * 3


def client_for(handler, calls: list):
    def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)
    return httpx.Client(transport=httpx.MockTransport(wrapped))


@pytest.fixture
def report(analyses, tmp_path):
    analysis = analyses["quillfield_seed.pptx"].model_copy(deep=True)
    pdf, js = write_outputs(analysis, rules_settings(tmp_path), tmp_path / "out")
    return analysis, pdf, js


@pytest.fixture
def email_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", FAKE_KEY)
    return rules_settings(tmp_path).with_overrides(email_mode="on")


def test_email_payload_has_summary_and_attachments(report, email_settings):
    analysis, pdf, js = report
    calls: list[httpx.Request] = []
    client = client_for(lambda r: httpx.Response(200, json={"id": "email_123"}), calls)
    result = en.send_analysis_email(analysis, pdf, js, email_settings, source_filename="quillfield.pptx", client=client)

    assert result.sent and result.email_id == "email_123"
    request = calls[0]
    assert str(request.url) == en.RESEND_ENDPOINT
    assert request.headers["Authorization"] == f"Bearer {FAKE_KEY}"
    assert request.headers["Idempotency-Key"].startswith("tv-")
    body = json.loads(request.content)
    assert body["to"] == ["Info@tencapital.group"]
    assert body["from"].endswith("@tencapital.group>")
    assert "Quillfield" in body["subject"] and "/100" in body["subject"] and "TRACTION APPEARS OVERSTATED" in body["subject"]
    names = [a["filename"] for a in body["attachments"]]
    assert names[0].endswith(".pdf") and names[1].endswith(".json")
    assert base64.b64decode(body["attachments"][0]["content"]).startswith(b"%PDF")
    for section in ("BOTTOM LINE", "WHAT THE COMPANY CLAIMS", "WHAT THE EVIDENCE SHOWS", "RED FLAGS / VERIFICATION ITEMS",
                    "INVESTOR QUESTIONS", "KEY FINDINGS", "TRACTION CREDIBILITY SCORE", "Confidential"):
        assert section in body["html"], section
    assert analysis.diligence_questions[0].question.split(";")[0][:40] in body["text"]


def test_default_recipient_and_email_mode_from_environment(monkeypatch):
    monkeypatch.delenv("TV_EMAIL_TO", raising=False)
    monkeypatch.setenv("TV_EMAIL_ENABLED", "auto")
    settings = get_settings()
    assert settings.email_to == DEFAULT_EMAIL_TO == ("Info@tencapital.group",)
    assert settings.email_mode == "auto"
    monkeypatch.setenv("TV_EMAIL_TO", "a@x.com, b@y.com ,")
    monkeypatch.setenv("TV_EMAIL_ENABLED", "false")
    settings = get_settings()
    assert settings.email_to == ("a@x.com", "b@y.com") and not settings.email_enabled()


def test_nothing_is_sent_when_disabled_or_unkeyed(report, tmp_path, monkeypatch):
    analysis, pdf, js = report
    calls: list[httpx.Request] = []
    client = client_for(lambda r: httpx.Response(200, json={"id": "x"}), calls)
    off = en.send_analysis_email(analysis, pdf, js, rules_settings(tmp_path), client=client)
    monkeypatch.setenv("RESEND_API_KEY", "")
    auto = en.send_analysis_email(analysis, pdf, js, rules_settings(tmp_path).with_overrides(email_mode="auto"), client=client)
    assert not off.sent and not auto.sent and calls == []


def test_errors_are_actionable_and_never_echo_the_key(report, email_settings):
    analysis, pdf, js = report
    calls: list[httpx.Request] = []
    client = client_for(lambda r: httpx.Response(401, json={"message": f"API key {FAKE_KEY} is invalid"}), calls)
    result = en.send_analysis_email(analysis, pdf, js, email_settings, client=client, sleep=lambda s: None)
    assert not result.sent
    assert "401" in result.detail and FAKE_KEY not in result.detail
    assert len(calls) == 1, "authentication errors are not retried"


def test_transient_failures_are_retried(report, email_settings):
    analysis, pdf, js = report
    responses = iter([httpx.Response(503, json={"message": "unavailable"}), httpx.Response(200, json={"id": "ok"})])
    calls: list[httpx.Request] = []
    result = en.send_analysis_email(analysis, pdf, js, email_settings, client=client_for(lambda r: next(responses), calls),
                                    sleep=lambda s: None)
    assert result.sent and len(calls) == 2


def test_network_failure_is_not_fatal(report, email_settings):
    analysis, pdf, js = report

    def boom(request):
        raise httpx.ConnectError("offline", request=request)

    calls: list[httpx.Request] = []
    result = en.send_analysis_email(analysis, pdf, js, email_settings, client=client_for(boom, calls), sleep=lambda s: None)
    assert not result.sent and "Could not reach Resend" in result.detail and len(calls) == en.MAX_ATTEMPTS


def test_pipeline_emails_each_analysis(deck_dir, email_settings, monkeypatch, tmp_path):
    sent = []

    def fake_send(analysis, pdf_path, json_path, settings, source_filename=None, **kwargs):
        sent.append((analysis.company.name.value, pdf_path.is_file(), json_path.is_file(), source_filename))
        return en.EmailResult(sent=True, detail="Emailed", recipients=list(settings.email_to))

    monkeypatch.setattr(en, "send_analysis_email", fake_send)
    result = analyze_file(deck_dir / "tallyworks_series_a.pdf", "tallyworks.pdf", email_settings, tmp_path / "a", today=TODAY)
    assert result.email.sent and sent == [("Tallyworks", True, True, "tallyworks.pdf")]
    analyze_file(deck_dir / "tallyworks_series_a.pdf", "tallyworks.pdf", email_settings, tmp_path / "b", today=TODAY, send_email=False)
    assert len(sent) == 1, "send_email=False (CLI --no-email) suppresses the send"


def test_broken_email_step_never_fails_the_analysis(deck_dir, email_settings, monkeypatch, tmp_path):
    def broken_send(*args, **kwargs):
        raise ModuleNotFoundError("No module named 'httpx'")

    monkeypatch.setattr(en, "send_analysis_email", broken_send)
    result = analyze_file(deck_dir / "tallyworks_series_a.pdf", "tallyworks.pdf", email_settings, tmp_path / "c", today=TODAY)
    assert result.pdf_path.is_file() and result.json_path.is_file()
    assert result.email.sent is False and "ModuleNotFoundError" in result.email.detail
    assert result.email.as_dict()["recipients"] == ["Info@tencapital.group"]
