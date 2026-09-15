from __future__ import annotations

import pytest

from traction_validation.analysis.numbers import find_count, find_money, find_percents, find_period, fmt_money, years_in
from traction_validation.upload import UploadValidationError, safe_filename, validate_upload


@pytest.mark.parametrize("text,value,assumed", [
    ("ARR of $1,300,000 as of July 2026", 1_300_000, False),
    ("$1.2M ARR", 1_200_000, False),
    ("1.2M ARR from 6 customers", 1_200_000, True),
    ("€850K revenue in 2025", 850_000, False),
    ("USD 2 million in bookings", 2_000_000, False),
])
def test_money(text, value, assumed):
    money = find_money(text)
    assert money and money[0].value == pytest.approx(value)
    assert money[0].currency_assumed is assumed


@pytest.mark.parametrize("text,nouns,value", [
    ("135 paying customers across retail", r"(?:paying)\s+customers?", 135),
    ("Over 1,200 registered users", r"users", 1200),
    ("Customers: 14", r"customers?", 14),
    ("six customers paying approximately $50K annually", r"customers?", 6),
    ("45k downloads", r"downloads?", 45_000),
])
def test_counts(text, nouns, value):
    count = find_count(text, nouns)
    assert count is not None and count.value == value


def test_counts_ignore_money_and_percentages():
    assert find_count("$50 customers", r"customers?") is None
    assert find_count("20% users", r"users") is None


@pytest.mark.parametrize("text,basis", [
    ("ARR of $1.3M as of July 2026", "point_in_time"),
    ("Revenue in 2025", "period"),
    ("Q2 2026 revenue", "period"),
    ("$2M revenue to date", "cumulative"),
    ("LTM revenue $900K", "period"),
    ("revenue $2M", "not_disclosed"),
])
def test_periods(text, basis):
    assert find_period(text)[1] == basis


def test_years_and_formatting():
    assert years_in("2025 2026E") == [(2025, False), (2026, True)]
    assert [fmt_money(v) for v in (1_300_000, 850_000, 12_500_000, 950)] == ["$1.3M", "$850K", "$12.5M", "$950"]
    assert find_percents("NRR of 118%")[0].value == 118


def test_upload_validation(tmp_path):
    pdf = tmp_path / "deck.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    assert validate_upload(pdf, "deck.pdf", 5).file_type == "pdf"
    with pytest.raises(UploadValidationError, match="does not match"):
        validate_upload(pdf, "deck.pptx", 5)
    with pytest.raises(UploadValidationError, match="Unsupported"):
        validate_upload(pdf, "deck.docx", 5)
    text = tmp_path / "notes.pdf"
    text.write_text("hello")
    with pytest.raises(UploadValidationError, match="not a valid"):
        validate_upload(text, "notes.pdf", 5)
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(UploadValidationError, match="empty"):
        validate_upload(empty, "empty.pdf", 5)
    assert safe_filename("../../etc/pass wd?.pdf") == "pass wd_.pdf"
