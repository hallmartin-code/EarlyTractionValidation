"""The blank structural template must describe exactly what the application produces, and nothing else."""

from __future__ import annotations

import re

import pymupdf

from traction_validation.analysis.scoring import COMPONENTS
from traction_validation.reports.pdf_generator import BREAKDOWN_COLUMNS, COMPONENT_SHORT, CONFIDENTIAL_LINE, SECTION_TITLES
from traction_validation.reports.report_template import build_template_analysis, generate_template_pdf

from samples.build_sample_decks import SPECS
from tests.conftest import TODAY, extract, rules_settings

FIXED_LABELS = ([*SECTION_TITLES, *BREAKDOWN_COLUMNS, *COMPONENT_SHORT.values(), CONFIDENTIAL_LINE, "TRACTION VALIDATION REVIEW",
                 "Commercial stage:", "Compiled on", "by TEN Capital Network", "Sector:", "Stage:", "Raise:", "Source:", "slides",
                 "Confirmed paying demand:", "Paid pilots, orders & signed contracts:", "Unpaid pilots, trials & identifiable usage:",
                 "LOIs, partnerships & qualified pipeline:", "Users, downloads & stated pipeline:", "Unsupported or unclear claims:"])


def pdf_text(path) -> str:
    with pymupdf.open(path) as document:
        assert document.page_count == 1
        return " ".join(document[0].get_text().split())


def flat(text: str) -> str:
    return " ".join(text.split())


def test_template_renders_one_clean_page(tmp_path):
    result = generate_template_pdf(tmp_path / "template.pdf", rules_settings(tmp_path))
    assert result.level == 0, "the template must fit at the full text budget"
    assert all(c.passed for c in result.checks), [c for c in result.checks if not c.passed]


def test_template_contains_every_section_column_and_fixed_text(tmp_path):
    text = pdf_text(generate_template_pdf(tmp_path / "template.pdf", rules_settings(tmp_path)).path)
    for label in FIXED_LABELS:
        assert flat(label) in text, label
    for placeholder in ("[COMPANY NAME]", "XX", "[CONCLUSION]", "[COMMERCIAL STAGE]", "NN", "S#", "L#", "[MONTH D, YYYY]"):
        assert placeholder in text, placeholder


def test_template_carries_no_company_or_analysis_data(tmp_path):
    text = pdf_text(generate_template_pdf(tmp_path / "template.pdf", rules_settings(tmp_path)).path)
    for spec in SPECS.values():
        assert spec["name"] not in text
    numbers = set(re.findall(r"\d+", text))
    allowed = {"0", "1", "2", "3", "4", "5", "10", "15", "20", "25", "100"}  # levels, list numbers, component maxima, /100, page number
    assert numbers <= allowed, numbers - allowed
    analysis = build_template_analysis()
    assert analysis.document.sha256 == "" and analysis.customer_evidence.paying_customer_count is None
    assert analysis.revenue_evidence.annualized_revenue is None


def test_template_shows_every_list_at_full_extent(tmp_path):
    text = pdf_text(generate_template_pdf(tmp_path / "template.pdf", rules_settings(tmp_path)).path)
    assert text.count("[EXACT CLAIM WORDING]") == 5 + 7   # claims column + breakdown rows
    assert text.count("[RED FLAG | VERIFY]") == 5
    assert len(re.findall(r"\[FINDING \d", text)) == 5
    assert len(re.findall(r"\[QUESTION \d", text)) == 5
    for level in range(6):
        assert f"L{level}" in text


def test_template_matches_structure_of_a_live_report(tmp_path, deck_dir):
    from traction_validation.pipeline import build_analysis, write_outputs

    settings = rules_settings(tmp_path)
    live_analysis = build_analysis(extract(deck_dir / "quillfield_seed.pptx", settings), settings, today=TODAY)
    live_pdf, _ = write_outputs(live_analysis, settings, tmp_path / "live")
    live = pdf_text(live_pdf)
    template = pdf_text(generate_template_pdf(tmp_path / "template.pdf", settings).path)
    for label in FIXED_LABELS:
        assert (flat(label) in live) == (flat(label) in template), label
    assert [(c.key, c.name, c.max_score) for c in live_analysis.score.components] == COMPONENTS
