from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from samples.build_sample_decks import SPECS, build_pdf, build_pptx  # noqa: E402
from traction_validation.analysis.claims import extract_claims  # noqa: E402
from traction_validation.analysis.profile import detect_business_model  # noqa: E402
from traction_validation.config import Settings  # noqa: E402
from traction_validation.extractors.base import DeckDocument, Slide, finalize_deck  # noqa: E402
from traction_validation.extractors.registry import extract_document  # noqa: E402
from traction_validation.pipeline import build_analysis  # noqa: E402
from traction_validation.upload import validate_upload  # noqa: E402

TODAY = date(2026, 9, 15)

# Tests must never send real email: the local .env may hold a live RESEND_API_KEY, and load_dotenv() never
# overrides variables that are already present. Email tests enable sending explicitly with a fake key and a mock transport.
import os  # noqa: E402

os.environ["TV_EMAIL_ENABLED"] = "false"
os.environ["RESEND_API_KEY"] = ""


def rules_settings(tmp: Path | None = None) -> Settings:
    base = Settings(engine="rules", ocr_enabled=False)
    if tmp is not None:
        base = base.with_overrides(output_dir=tmp / "out", upload_dir=tmp / "uploads")
    return base


def extract(path: Path, settings: Settings | None = None) -> DeckDocument:
    settings = settings or rules_settings()
    validated = validate_upload(path, path.name, settings.max_upload_mb)
    return extract_document(path, validated.file_type, settings, path.name)


def make_deck(*slides: tuple[str, list[str]] | tuple[str, list[str], list[list[str]]], name: str = "test_deck.pdf") -> DeckDocument:
    """Build an in-memory deck: (title, statements[, table]) per slide."""
    built = []
    for number, spec in enumerate(slides, start=1):
        title, statements = spec[0], list(spec[1])
        slide = Slide(number=number, title=title, statements=statements)
        if len(spec) > 2 and spec[2]:
            slide.tables = [spec[2]]  # type: ignore[misc]
        built.append(slide)
    deck = DeckDocument(filename=name, file_type="pdf", sha256="0" * 64, slides=built)
    finalize_deck(deck)
    return deck


def claims_for(*slides, today: date = TODAY):
    deck = make_deck(*slides)
    return extract_claims(deck, detect_business_model(deck), today).claims


@pytest.fixture(scope="session")
def deck_dir(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("decks")
    for stem, spec in SPECS.items():
        build_pptx(spec, directory / f"{stem}.pptx")
        build_pdf(spec, directory / f"{stem}.pdf")
    return directory


@pytest.fixture(scope="session")
def analyses(deck_dir) -> dict:
    settings = rules_settings()
    results = {}
    for stem in SPECS:
        for ext in ("pptx", "pdf"):
            results[f"{stem}.{ext}"] = build_analysis(extract(deck_dir / f"{stem}.{ext}", settings), settings, today=TODAY)
    return results


@pytest.fixture
def settings(tmp_path) -> Settings:
    return rules_settings(tmp_path)
