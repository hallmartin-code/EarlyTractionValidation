"""PowerPoint (.pptx) extraction with python-pptx: text frames, grouped shapes, tables, charts and speaker notes."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from traction_validation.extractors.base import BaseExtractor, ExtractionError, Slide
from traction_validation.utils.logging_setup import get_logger
from traction_validation.utils.text import clean_text

log = get_logger("extract.pptx")


class PptxExtractor(BaseExtractor):
    file_type = "pptx"

    def _extract_slides(self, path: Path, warnings: list[str]) -> list[Slide]:
        try:
            presentation = Presentation(str(path))
        except Exception as exc:  # PackageNotFoundError, BadZipFile, lxml errors, KeyError on broken parts
            raise ExtractionError(f"The PowerPoint file could not be opened ({type(exc).__name__}); "
                                  "it may be corrupted.") from exc
        slides: list[Slide] = []
        for index, pptx_slide in enumerate(presentation.slides, start=1):
            slide = Slide(number=index)
            try:
                title_shape = pptx_slide.shapes.title
                if title_shape is not None and title_shape.has_text_frame:
                    slide.title = clean_text(title_shape.text_frame.text)
                for shape in pptx_slide.shapes:
                    self._walk(shape, slide, warnings)
                if pptx_slide.has_notes_slide and pptx_slide.notes_slide.notes_text_frame is not None:
                    notes = pptx_slide.notes_slide.notes_text_frame.text
                    slide.notes = [line for line in (clean_text(x) for x in notes.splitlines()) if line]
            except Exception as exc:
                log.warning("Slide %d could not be fully parsed: %s", index, type(exc).__name__)
                warnings.append(f"Slide {index} could not be fully parsed; some content may be missing.")
            slides.append(slide)
        return slides

    def _walk(self, shape, slide: Slide, warnings: list[str]) -> None:
        shape_type = getattr(shape, "shape_type", None)
        if shape_type == MSO_SHAPE_TYPE.GROUP:
            for child in shape.shapes:
                self._walk(child, slide, warnings)
            return
        if shape_type == MSO_SHAPE_TYPE.PICTURE or (shape_type == MSO_SHAPE_TYPE.PLACEHOLDER and hasattr(shape, "image")):
            slide.image_count += 1
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            if slide.title and shape.text_frame.text.strip() == slide.title:
                return  # title placeholder already captured
            for paragraph in shape.text_frame.paragraphs:
                text = clean_text(paragraph.text)
                if text:
                    slide.statements.append(text)
        if getattr(shape, "has_table", False) and shape.has_table:
            grid = [[clean_text(cell.text) for cell in row.cells] for row in shape.table.rows]
            grid = [row for row in grid if any(row)]
            if grid:
                slide.tables.append(grid)
                slide.statements.extend(" | ".join(cell for cell in row if cell) for row in grid)
        if getattr(shape, "has_chart", False) and shape.has_chart:
            try:
                slide.statements.extend(_chart_statements(shape.chart))
            except Exception:
                warnings.append(f"A chart on slide {slide.number} could not be read.")


def _chart_statements(chart) -> list[str]:
    statements = []
    title = ""
    if chart.has_title and chart.chart_title.has_text_frame:
        title = clean_text(chart.chart_title.text_frame.text)
    categories = [str(c) for c in chart.plots[0].categories] if chart.plots else []
    for plot in chart.plots:
        for series in plot.series:
            pairs = ", ".join(f"{cat}: {val:g}" for cat, val in zip(categories, series.values) if val is not None)
            if pairs:
                label = " - ".join(x for x in (title, clean_text(series.name or "")) if x)
                statements.append(f"{label or 'Chart'} | {pairs}")
    return statements
