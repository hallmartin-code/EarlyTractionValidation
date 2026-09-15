"""End-to-end behaviour on the fictional sample decks, in both PPTX and PDF form."""

from __future__ import annotations

import pytest

from traction_validation.models.schemas import CommercialStage, Conclusion, IssueStatus
from traction_validation.utils.text import normalize_for_match

FORMATS = ["pptx", "pdf"]


@pytest.mark.parametrize("ext", FORMATS)
def test_quillfield_is_overstated(analyses, ext):
    a = analyses[f"quillfield_seed.{ext}"]
    assert a.assessment.conclusion == Conclusion.OVERSTATED
    assert a.score.total < 40
    checks = {i.check for i in a.consistency_issues if i.status == IssueStatus.RED_FLAG}
    assert {"ARR reconciliation", "LOIs presented as contracts", "Pipeline presented as revenue", "Forecast blended with historical"} <= checks
    assert a.company.name.value == "Quillfield" and a.company.raise_amount.value.startswith("$4M")


@pytest.mark.parametrize("ext", FORMATS)
def test_tallyworks_is_substantiated(analyses, ext):
    a = analyses[f"tallyworks_series_a.{ext}"]
    assert a.assessment.conclusion in {Conclusion.SUBSTANTIATED, Conclusion.MOSTLY_SUBSTANTIATED}
    assert a.score.total >= 70
    assert a.score.stage == CommercialStage.REPEATABLE_REVENUE
    assert not [i for i in a.consistency_issues if i.status == IssueStatus.RED_FLAG]
    assert a.customer_evidence.paying_customer_count == 48
    assert a.revenue_evidence.annualized_revenue == pytest.approx(2_400_000)


@pytest.mark.parametrize("ext", FORMATS)
def test_lumen_is_pilot_stage_without_paying_demand(analyses, ext):
    a = analyses[f"lumen_pathways_preseed.{ext}"]
    assert a.score.stage == CommercialStage.PILOT
    assert a.assessment.conclusion in {Conclusion.REQUIRES_VERIFICATION, Conclusion.INSUFFICIENT}
    assert not any(c.evidence_level == 5 for c in a.claims)
    assert not a.revenue_evidence.revenue_claimed


@pytest.mark.parametrize("ext", FORMATS)
def test_orbitra_is_insufficient(analyses, ext):
    a = analyses[f"orbitra_sparse.{ext}"]
    assert a.assessment.conclusion == Conclusion.INSUFFICIENT
    assert a.score.stage == CommercialStage.INTEREST


def test_every_claim_is_traceable_to_its_slide(analyses, deck_dir):
    from tests.conftest import extract

    for key, a in analyses.items():
        deck = extract(deck_dir / key)
        for claim in a.claims:
            slide = deck.slide(claim.slide)
            assert slide is not None, (key, claim.id)
            text = normalize_for_match(" ".join([slide.title, *slide.statements, *(" ".join(r) for t in slide.tables for r in t)]))
            tokens = [t.strip(".,:;") for t in normalize_for_match(claim.claim).split()]
            tokens = [t for t in tokens if len(t) > 2]
            found = sum(t in text for t in tokens)
            assert found >= 0.8 * len(tokens), (key, claim.id, claim.claim)


def test_pptx_and_pdf_agree_on_conclusion(analyses):
    for stem in ("quillfield_seed", "tallyworks_series_a", "lumen_pathways_preseed", "orbitra_sparse"):
        assert analyses[f"{stem}.pptx"].assessment.conclusion == analyses[f"{stem}.pdf"].assessment.conclusion


def test_json_round_trip(analyses):
    from traction_validation.models.schemas import TractionAnalysis

    a = analyses["quillfield_seed.pptx"]
    restored = TractionAnalysis.model_validate_json(a.model_dump_json())
    assert restored.score.total == a.score.total and len(restored.claims) == len(a.claims)
