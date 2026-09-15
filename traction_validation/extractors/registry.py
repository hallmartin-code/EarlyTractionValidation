"""Extractor registry. Add a format by implementing `BaseExtractor` and registering it here."""

from __future__ import annotations

from pathlib import Path

from traction_validation.config import Settings
from traction_validation.extractors.base import BaseExtractor, DeckDocument, ExtractionError
from traction_validation.extractors.pdf_extractor import PdfExtractor
from traction_validation.extractors.ppt_extractor import LegacyPptExtractor
from traction_validation.extractors.pptx_extractor import PptxExtractor
from traction_validation.utils.logging_setup import get_logger

log = get_logger("extract")

EXTRACTORS: dict[str, type[BaseExtractor]] = {
    "pdf": PdfExtractor,
    "pptx": PptxExtractor,
    "ppt": LegacyPptExtractor,
}


def extract_document(path: Path, file_type: str, settings: Settings, display_name: str | None = None) -> DeckDocument:
    extractor_cls = EXTRACTORS.get(file_type)
    if extractor_cls is None:
        raise ExtractionError(f"No extractor registered for '{file_type}'.")
    extractor = extractor_cls(max_slides=settings.max_slides, ocr_enabled=settings.ocr_enabled,
                              soffice_path=settings.soffice_path)
    deck = extractor.extract(path, display_name=display_name)
    log.info("Extracted %s: %d slides, %d with text, %d image-only", deck.filename, deck.slide_count,
             deck.text_slide_count, len(deck.image_only_slides))
    return deck
