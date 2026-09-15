"""Post-render PDF checks: page count, readability, clipping, overlap, required sections and font embedding."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pymupdf

from traction_validation.models.schemas import QCCheck

REQUIRED_SECTIONS = ["TRACTION VALIDATION REVIEW", "TRACTION CREDIBILITY", "WHAT THE COMPANY CLAIMS", "WHAT THE EVIDENCE SHOWS",
                     "TRACTION BREAKDOWN", "KEY FINDINGS", "RED FLAGS / VERIFICATION ITEMS", "INVESTOR QUESTIONS", "BOTTOM LINE",
                     "Confidential – for recipients only."]
EDGE_TOLERANCE = 8.0


def _lines(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, str, float, int]]:
    lines = []
    for block_no, block in enumerate(page.get_text("dict")["blocks"]):
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            if not text:
                continue
            size = min(span["size"] for span in line["spans"] if span["text"].strip())
            lines.append((pymupdf.Rect(line["bbox"]), text, size, block_no))
    return lines


def run_pdf_checks(path: Path, min_font_size: float = 6.5) -> list[QCCheck]:
    checks: list[QCCheck] = []
    with pymupdf.open(path) as document:
        pages = document.page_count
        checks.append(QCCheck(name="PDF is exactly one page", passed=pages == 1, details=f"{pages} page(s)."))
        page = document[0]
        rect = page.rect
        checks.append(QCCheck(name="US Letter page size", passed=abs(rect.width - 612) < 1 and abs(rect.height - 792) < 1,
                              details=f"{rect.width:.0f} × {rect.height:.0f} pt."))
        lines = _lines(page)
        text = page.get_text()

        small = [(t, round(s, 1)) for _, t, s, _ in lines if s < min_font_size - 0.05]
        checks.append(QCCheck(name="All text is readable", passed=not small and "�" not in text,
                              details=f"Smallest text {min((s for *_, s, _ in lines), default=0):.1f} pt across {len(lines)} lines"
                                      + (f"; below minimum: {small[:2]}" if small else "") + ("; missing glyphs found" if "�" in text else "") + "."))

        outside = [t for r, t, _, _ in lines if r.x0 < EDGE_TOLERANCE or r.y0 < EDGE_TOLERANCE or r.x1 > rect.width - EDGE_TOLERANCE
                   or r.y1 > rect.height - EDGE_TOLERANCE]
        checks.append(QCCheck(name="No clipped content", passed=not outside,
                              details="All text within page margins." if not outside else f"Near/over edge: {outside[:3]}"))

        overlaps = []
        for (r1, t1, _, b1), (r2, t2, _, b2) in combinations(lines, 2):
            if b1 == b2:
                continue
            inter = r1 & r2
            if inter.is_empty:
                continue
            smaller = min(r1.get_area(), r2.get_area()) or 1
            if inter.get_area() / smaller > 0.25 and inter.height > 2.5 and inter.width > 3:
                overlaps.append(f"{t1[:25]!r} / {t2[:25]!r}")
        checks.append(QCCheck(name="No overlapping text", passed=not overlaps,
                              details="No overlapping text lines." if not overlaps else f"Overlaps: {overlaps[:3]}"))

        flat = " ".join(text.split())
        missing = [s for s in REQUIRED_SECTIONS if s.lower() not in flat.lower()]
        checks.append(QCCheck(name="Required report sections present", passed=not missing,
                              details="All sections present." if not missing else f"Missing: {missing}"))

        fonts = page.get_fonts()
        unembedded = [f[3] for f in fonts if f[1] not in {"ttf", "cff", "type1c", "opentype", "n/a"} and "Helvetica" not in f[3]]
        checks.append(QCCheck(name="Fonts embedded", passed=not unembedded,
                              details=f"{len(fonts)} font(s): {', '.join(sorted({f[3].split('+')[-1] for f in fonts}))}."))
    return checks


def render_preview(pdf_path: Path, png_path: Path, dpi: int = 110) -> Path:
    with pymupdf.open(pdf_path) as document:
        document[0].get_pixmap(dpi=dpi).save(png_path)
    return png_path
