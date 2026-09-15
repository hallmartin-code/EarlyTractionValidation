"""Format-neutral document model and the extractor interface.

Slide/page numbers are 1-based and preserved from the source file so that every
statement can be traced back to where it appears. New formats plug in by subclassing
`BaseExtractor` and registering the class in `extractors.registry.EXTRACTORS`.
"""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from traction_validation.utils.text import clean_text, is_bullet_only, normalize_for_match, strip_bullet

IMAGE_ONLY_CHAR_THRESHOLD = 40


class ExtractionError(RuntimeError):
    """The document could not be read."""


@dataclass
class Slide:
    number: int
    title: str = ""
    statements: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    image_count: int = 0
    ocr_used: bool = False

    @property
    def text(self) -> str:
        return "\n".join(self.statements)

    @property
    def char_count(self) -> int:
        return sum(len(s) for s in self.statements)

    @property
    def image_only(self) -> bool:
        return self.char_count < IMAGE_ONLY_CHAR_THRESHOLD and self.image_count > 0

    def searchable(self) -> list[tuple[str, bool]]:
        """(statement, in_notes) pairs, title first."""
        items = [(s, False) for s in self.statements]
        if self.title and not any(normalize_for_match(self.title) == normalize_for_match(s) for s, _ in items):
            items.insert(0, (self.title, False))
        return items + [(n, True) for n in self.notes]

    def contains(self, quote: str) -> bool:
        """True when `quote` appears verbatim (after normalization) in this slide's title, text, tables or notes."""
        needle = normalize_for_match(quote)
        if not needle:
            return False
        haystack = normalize_for_match(" ".join([self.title, *self.statements, *self.notes,
                                                 *(" ".join(r) for t in self.tables for r in t)]))
        return needle in haystack


@dataclass
class DeckDocument:
    filename: str
    file_type: str
    sha256: str
    slides: list[Slide]
    warnings: list[str] = field(default_factory=list)
    boilerplate: list[str] = field(default_factory=list)

    @property
    def slide_count(self) -> int:
        return len(self.slides)

    @property
    def full_text(self) -> str:
        return "\n".join(f"{s.title}\n{s.text}\n" + "\n".join(s.notes) for s in self.slides)

    @property
    def image_only_slides(self) -> list[int]:
        return [s.number for s in self.slides if s.image_only]

    @property
    def text_slide_count(self) -> int:
        return sum(1 for s in self.slides if s.char_count >= IMAGE_ONLY_CHAR_THRESHOLD)

    def slide(self, number: int) -> Slide | None:
        return next((s for s in self.slides if s.number == number), None)


class BaseExtractor(ABC):
    file_type: str = ""

    def __init__(self, max_slides: int = 300, ocr_enabled: bool = True, soffice_path: str | None = None) -> None:
        self.max_slides = max_slides
        self.ocr_enabled = ocr_enabled
        self.soffice_path = soffice_path

    @abstractmethod
    def _extract_slides(self, path: Path, warnings: list[str]) -> list[Slide]:
        """Return raw slides. Raise ExtractionError on unreadable input."""

    def extract(self, path: Path, display_name: str | None = None) -> DeckDocument:
        warnings: list[str] = []
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        slides = self._extract_slides(path, warnings)
        if not slides:
            raise ExtractionError("The document contains no pages or slides.")
        if len(slides) > self.max_slides:
            warnings.append(f"Only the first {self.max_slides} of {len(slides)} slides were analyzed.")
            slides = slides[: self.max_slides]
        deck = DeckDocument(filename=display_name or path.name, file_type=self.file_type, sha256=digest,
                            slides=slides, warnings=warnings)
        finalize_deck(deck)
        return deck


_PAGE_NUMBER = re.compile(r"^(?:page\s*)?\d{1,3}(?:\s*(?:/|of)\s*\d{1,3})?$", re.IGNORECASE)


def finalize_deck(deck: DeckDocument) -> None:
    """Clean statements, drop duplicates, page numbers and cross-slide boilerplate; record warnings."""
    for slide in deck.slides:
        slide.title = clean_text(strip_bullet(slide.title))
        slide.statements = _clean_statements(slide.statements)
        slide.notes = _clean_statements(slide.notes)
        if not slide.title and slide.statements:
            first = slide.statements[0]
            if len(first) <= 80:
                slide.title = first

    if deck.slide_count >= 3:
        def key(text: str) -> str:
            return re.sub(r"\d+", "#", normalize_for_match(text))

        counts: Counter[str] = Counter()
        for slide in deck.slides:
            counts.update({key(s) for s in slide.statements})
        threshold = deck.slide_count if deck.slide_count < 5 else max(3, int(deck.slide_count * 0.6))
        boiler = {text for text, n in counts.items() if n >= threshold and len(text) <= 120}
        if boiler:
            deck.boilerplate = sorted(boiler)
            for slide in deck.slides:
                kept = [s for s in slide.statements if key(s) not in boiler]
                slide.statements = kept if kept or slide.number > 1 else slide.statements

    image_only = deck.image_only_slides
    if image_only:
        deck.warnings.append(
            f"{len(image_only)} of {deck.slide_count} slides are image-based with little or no extractable text "
            f"(slides {', '.join(map(str, image_only[:12]))}{'…' if len(image_only) > 12 else ''}); "
            "traction shown only inside images (logos, charts, screenshots) was not analyzed.")
    if deck.text_slide_count == 0:
        deck.warnings.append("No machine-readable text was found; traction claims could not be extracted.")


def _clean_statements(statements: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in statements:
        text = clean_text(strip_bullet(clean_text(raw)))
        if not text or is_bullet_only(text) or _PAGE_NUMBER.match(text):
            continue
        key = normalize_for_match(text)
        if not key or key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
    return cleaned
