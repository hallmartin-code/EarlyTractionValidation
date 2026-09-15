"""One-page PDF output, QC checks under stress, and the web API."""

from __future__ import annotations

import importlib

import pymupdf
import pytest
from fastapi.testclient import TestClient

from traction_validation.pipeline import analyze_file, build_analysis, write_outputs

from tests.conftest import TODAY, make_deck, rules_settings


@pytest.mark.parametrize("stem", ["quillfield_seed", "tallyworks_series_a", "lumen_pathways_preseed", "orbitra_sparse"])
def test_sample_pdfs_are_one_page_and_pass_qc(deck_dir, tmp_path, stem):
    settings = rules_settings(tmp_path)
    result = analyze_file(deck_dir / f"{stem}.pptx", f"{stem}.pptx", settings, tmp_path / "out", today=TODAY)
    assert all(c.passed for c in result.analysis.quality_control), [c for c in result.analysis.quality_control if not c.passed]
    with pymupdf.open(result.pdf_path) as document:
        assert document.page_count == 1
        assert abs(document[0].rect.width - 612) < 1 and abs(document[0].rect.height - 792) < 1
        text = document[0].get_text()
    for section in ("TRACTION VALIDATION REVIEW", "WHAT THE COMPANY CLAIMS", "WHAT THE EVIDENCE SHOWS", "TRACTION BREAKDOWN",
                    "KEY FINDINGS", "INVESTOR QUESTIONS", "BOTTOM LINE", "Confidential – for recipients only."):
        assert section in text
    assert result.json_path.exists()


def test_dense_deck_still_fits_one_page(tmp_path):
    long = ("including enterprise health systems across North America, Europe and Asia-Pacific with multi-year terms, "
            "implementation services, dedicated success managers and expansion clauses tied to additional facilities")
    slides = [("A Very Long Company Name Incorporated Holdings International", ["Series B", "Raising $40M Series B"])]
    for n in range(12):
        slides.append((f"Traction {n}", [f"ARR of ${n + 1}.5M as of June 2026 {long}", f"{20 + n} paying customers {long}",
                                         f"Pilots with Alpha{n} Health, Beta{n} Clinics and Gamma{n} Care {long}",
                                         f"{n + 3} signed LOIs worth ${n + 2}M in contracted revenue {long}",
                                         f"{(n + 1) * 10000} registered users and growing 300% {long}"]))
    settings = rules_settings(tmp_path)
    analysis = build_analysis(make_deck(*slides), settings, today=TODAY)
    pdf_path, _ = write_outputs(analysis, settings, tmp_path / "out")
    with pymupdf.open(pdf_path) as document:
        assert document.page_count == 1
    assert all(c.passed for c in analysis.quality_control)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TV_ENGINE", "rules")
    monkeypatch.setenv("TV_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("TV_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("TV_OCR_ENABLED", "false")
    monkeypatch.delenv("TV_APP_PASSWORD", raising=False)
    import traction_validation.app as app_module

    importlib.reload(app_module)
    return TestClient(app_module.app)


def test_health_and_index(client):
    assert client.get("/health").json()["status"] == "ok"
    page = client.get("/")
    assert page.status_code == 200 and "__TV_CONFIG__" not in page.text and '"engine": "rules"' in page.text


def test_analyze_endpoint(client, deck_dir):
    with open(deck_dir / "quillfield_seed.pptx", "rb") as handle:
        response = client.post("/analyze", files={"deck": ("quillfield_seed.pptx", handle, "application/octet-stream")})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["conclusion"] == "TRACTION APPEARS OVERSTATED" and len(data["questions"]) == 5
    pdf = client.get(f"/reports/{data['report_id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get(f"/reports/{data['report_id']}/json").json()["score"]["total"] == data["score"]


def test_analyze_rejects_bad_uploads(client):
    response = client.post("/analyze", files={"deck": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 415
    response = client.post("/analyze", files={"deck": ("deck.pdf", b"PK\x03\x04not a pdf", "application/pdf")})
    assert response.status_code == 415
    assert client.get("/reports/../../etc/pdf").status_code == 404
