"""PDF extraction with PyMuPDF: block-level statements, slide titles by font size, tables, optional OCR.

Page numbers become slide numbers, so provenance matches the page a reader sees in the PDF.
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from traction_validation.extractors.base import IMAGE_ONLY_CHAR_THRESHOLD, BaseExtractor, ExtractionError, Slide
from traction_validation.utils.logging_setup import get_logger
from traction_validation.utils.text import clean_text, is_bullet_only

log = get_logger("extract.pdf")
_BULLET_LINE = re.compile(r"^\s*[•●▪■◦‣∙�-]\s*")
_MAX_TABLE_PAGES = 60


class PdfExtractor(BaseExtractor):
    file_type = "pdf"

    def _extract_slides(self, path: Path, warnings: list[str]) -> list[Slide]:
        try:
            document = pymupdf.open(path)
        except Exception as exc:  # PyMuPDF raises several exception types for malformed files
            raise ExtractionError(f"The PDF could not be opened ({type(exc).__name__}); it may be corrupted.") from exc
        with document:
            if document.needs_pass or document.is_encrypted:
                raise ExtractionError("The PDF is password-protected. Upload an unlocked copy.")
            if document.page_count == 0:
                raise ExtractionError("The PDF has no pages.")
            slides: list[Slide] = []
            ocr_unavailable = False
            for index, page in enumerate(document):
                if index >= self.max_slides:
                    slides.append(Slide(number=index + 1))  # counted for the truncation warning
                    continue
                try:
                    slide = self._page_to_slide(page, index + 1, with_tables=index < _MAX_TABLE_PAGES)
                except Exception as exc:
                    log.warning("Page %d could not be parsed: %s", index + 1, type(exc).__name__)
                    warnings.append(f"Page {index + 1} could not be parsed and was skipped.")
                    slide = Slide(number=index + 1)
                if self.ocr_enabled and not ocr_unavailable and slide.char_count < IMAGE_ONLY_CHAR_THRESHOLD \
                        and (slide.image_count or page.get_drawings()):
                    ocr_unavailable = not self._ocr(page, slide)
                slides.append(slide)
            return slides

    def _page_to_slide(self, page: pymupdf.Page, number: int, with_tables: bool) -> Slide:
        slide = Slide(number=number, image_count=len(page.get_images(full=False)))
        data = page.get_text("dict", sort=True)
        best_size, title_parts = 0.0, []
        page_height = page.rect.height or 1
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            lines: list[str] = []
            for line in block.get("lines", []):
                text = clean_text("".join(span.get("text", "") for span in line.get("spans", [])))
                if not text:
                    continue
                lines.append(text)
                size = max((span.get("size", 0) for span in line.get("spans", [])), default=0)
                top = line.get("bbox", (0, 0, 0, 0))[1]
                letters = sum(ch.isalpha() for ch in text)
                if top < page_height * 0.45 and len(text) <= 90 and letters >= max(3, len(text) * 0.5):
                    if size > best_size + 0.5:
                        best_size, title_parts = size, [text]
                    elif abs(size - best_size) <= 0.5 and len(" ".join(title_parts)) < 80:
                        title_parts.append(text)
            slide.statements.extend(_join_block_lines(lines))
        if title_parts:
            slide.title = " ".join(title_parts)
        if with_tables:
            slide.tables = _tables(page)
        return slide

    def _ocr(self, page: pymupdf.Page, slide: Slide) -> bool:
        """OCR an image-only page when Tesseract is installed. Returns False if OCR is unavailable."""
        try:
            textpage = page.get_textpage_ocr(dpi=200, full=True)
            text = page.get_text("text", textpage=textpage)
        except Exception:
            return False
        statements = _join_block_lines([line for line in (clean_text(x) for x in text.splitlines()) if line])
        if statements:
            slide.statements.extend(statements)
            slide.ocr_used = True
        return True


def _join_block_lines(lines: list[str]) -> list[str]:
    """Rejoin lines wrapped inside one text block; bullets and sentence ends start new statements."""
    statements: list[str] = []
    current = ""
    for line in lines:
        if is_bullet_only(line):
            if current:
                statements.append(current)
            current = ""
            continue
        starts_bullet = bool(_BULLET_LINE.match(line))
        line = _BULLET_LINE.sub("", line).strip()
        if not line:
            continue
        if not current:
            current = line
        elif starts_bullet or current.endswith((".", "!", "?", ":")) and line[:1].isupper():
            statements.append(current)
            current = line
        else:
            current = f"{current} {line}"
    if current:
        statements.append(current)
    return statements


def _tables(page: pymupdf.Page) -> list[list[list[str]]]:
    try:
        found = page.find_tables()
    except Exception:
        return []
    tables = []
    for table in found.tables:
        try:
            rows = table.extract()
        except Exception:
            continue
        grid = [[clean_text(cell or "") for cell in row] for row in rows if row and any(cell for cell in row)]
        if len(grid) >= 2 and max(len(r) for r in grid) >= 2:
            tables.append(grid)
    return tables
