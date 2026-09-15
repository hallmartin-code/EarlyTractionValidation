"""Extraction: slide provenance, tables, and error handling for unreadable files."""

from __future__ import annotations

import pytest

from traction_validation.extractors import ppt_extractor
from traction_validation.extractors.base import ExtractionError
from traction_validation.extractors.pdf_extractor import PdfExtractor
from traction_validation.extractors.pptx_extractor import PptxExtractor

from tests.conftest import extract


def test_pptx_titles_tables_and_slide_numbers(deck_dir):
    deck = extract(deck_dir / "tallyworks_series_a.pptx")
    assert deck.slide_count == 10 and deck.file_type == "pptx"
    history = deck.slide(6)
    assert history.title == "ARR History" and history.tables and history.tables[0][0][:2] == ["Metric", "2023"]
    assert any("48 paying customers" in s for s in deck.slide(5).statements)


def test_pdf_pages_become_slides(deck_dir):
    deck = extract(deck_dir / "quillfield_seed.pdf")
    assert deck.slide_count == 9 and deck.file_type == "pdf"
    assert deck.slide(5).title == "Traction"
    assert any(t for t in deck.slide(7).tables), "the revenue table should be detected on page 7"


def test_legacy_ppt_without_libreoffice(tmp_path, monkeypatch):
    monkeypatch.setattr(ppt_extractor, "find_soffice", lambda configured: None)
    path = tmp_path / "old.ppt"
    path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 512)
    with pytest.raises(ExtractionError, match="LibreOffice"):
        ppt_extractor.LegacyPptExtractor().extract(path)


def test_corrupt_files_raise_extraction_errors(tmp_path):
    pdf = tmp_path / "broken.pdf"
    pdf.write_bytes(b"%PDF-1.4\nthis is not a real pdf body")
    with pytest.raises(ExtractionError):
        PdfExtractor(ocr_enabled=False).extract(pdf)
    pptx = tmp_path / "broken.pptx"
    pptx.write_bytes(b"PK\x03\x04not really a zip archive")
    with pytest.raises(ExtractionError):
        PptxExtractor().extract(pptx)
