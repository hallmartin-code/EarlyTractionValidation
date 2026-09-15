"""One-page investor PDF (US Letter, ~0.5" margins) with ReportLab.

The layout is composed at the largest text budget first and measured; if it does not fit on one page, or fails
post-render QC, it is recomposed with a smaller font, tighter spacing and shorter text (never below 6.5 pt).

The same renderer draws the blank structural template (``reports/report_template.py``): passing
``TemplateSlots`` replaces every value derived from numbers, enums or dates with placeholders, so the
template can never describe a layout the application does not produce.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Flowable, Frame, Paragraph, Spacer, Table, TableStyle

from traction_validation import REPORT_TITLE
from traction_validation.analysis.describe import claim_brief, display_metric
from traction_validation.analysis.profile import company_display_name
from traction_validation.config import Settings
from traction_validation.models.schemas import (NOT_DISCLOSED, SHORT_CATEGORY_LABELS, Conclusion, Confidence, IssueStatus, QCCheck,
                                                TractionAnalysis, TractionClaim)
from traction_validation.utils.logging_setup import get_logger
from traction_validation.utils.text import shorten, slide_ref

log = get_logger("report")

PAGE_W, PAGE_H = letter
MARGIN_X = 36.0
MARGIN_TOP = 34.0
FOOTER_BASELINE = 20.0
FRAME_BOTTOM = 38.0
CONTENT_W = PAGE_W - 2 * MARGIN_X
FRAME_H = PAGE_H - MARGIN_TOP - FRAME_BOTTOM
MIN_FONT = 6.5
LEFT_COLUMN_W = 262.0
COLUMN_GAP = 14.0
BREAKDOWN_WIDTHS = [66, 150, 162, 106, 56]

NAVY = colors.HexColor("#0B1526")
INK = colors.HexColor("#1F2A37")
MUTED = colors.HexColor("#5C6E86")
RULE = colors.HexColor("#D5DCE5")
SOFT = colors.HexColor("#F3F5F8")
TEAL = colors.HexColor("#1B7F7C")
RED = colors.HexColor("#B42318")
AMBER = colors.HexColor("#A15C07")
GREEN = colors.HexColor("#1E6E4E")
WHITE = colors.white

LEVEL_COLORS = {5: "#1E6E4E", 4: "#2F7F74", 3: "#3F6792", 2: "#8A6A2F", 1: "#7C8796", 0: "#B42318"}
CONCLUSION_COLORS = {Conclusion.SUBSTANTIATED: GREEN, Conclusion.MOSTLY_SUBSTANTIATED: TEAL, Conclusion.REQUIRES_VERIFICATION: AMBER,
                     Conclusion.OVERSTATED: RED, Conclusion.INSUFFICIENT: colors.HexColor("#4B5563")}
CONFIDENCE_COLORS = {Confidence.HIGH: "#1E6E4E", Confidence.MEDIUM: "#A15C07", Confidence.LOW: "#B42318"}
COMPONENT_SHORT = {"paying_demand": "Paying demand", "revenue_quality": "Revenue quality", "customer_validation": "Customer validation",
                   "retention": "Retention / repeat", "growth": "Growth evidence", "evidence_quality": "Evidence quality",
                   "consistency": "Claim consistency"}
# Fixed report text, shared by live reports and the structural template.
SECTION_TITLES = ["TRACTION CREDIBILITY", "WHAT THE COMPANY CLAIMS", "WHAT THE EVIDENCE SHOWS", "TRACTION BREAKDOWN", "KEY FINDINGS",
                  "RED FLAGS / VERIFICATION ITEMS", "INVESTOR QUESTIONS", "BOTTOM LINE"]
BREAKDOWN_COLUMNS = ["Metric", "Claimed", "Evidence", "Classification", "Confidence"]
CONFIDENTIAL_LINE = "Confidential – for recipients only."
_GLYPHS = str.maketrans({"≈": "~", "→": "->", "≥": ">=", "≤": "<=", "✓": "", "⚑": "", " ": " ", " ": " "})


class LayoutError(RuntimeError):
    """The report could not be fitted on one page."""


@dataclass
class RenderResult:
    checks: list[QCCheck]
    level: int
    path: Path | None = None


@dataclass(frozen=True)
class Budget:
    body: float
    claims: int
    rows: int
    findings: int
    flags: int
    claim_chars: int
    cell_chars: int
    finding_chars: int
    question_chars: int
    flag_chars: int
    gap: float


BUDGETS = [
    Budget(7.6, 5, 7, 5, 5, 150, 120, 230, 260, 150, 5.0),
    Budget(7.3, 5, 6, 5, 5, 135, 105, 210, 240, 135, 4.2),
    Budget(7.1, 4, 6, 4, 4, 125, 95, 190, 230, 125, 3.6),
    Budget(6.9, 4, 5, 4, 4, 115, 85, 170, 210, 115, 3.0),
    Budget(6.7, 3, 5, 3, 3, 105, 75, 150, 190, 105, 2.6),
    Budget(6.5, 3, 4, 3, 3, 95, 65, 135, 170, 95, 2.2),
]


@dataclass(frozen=True)
class TemplateSlots:
    """Placeholder text for every value derived from numbers, enums or dates (structural template only)."""

    company: str
    score: str
    conclusion: str
    stage: str
    component_score: str
    slide: str
    slide_count: str
    engine: str
    level: str
    category: str
    overstated: str
    evidence: str
    confidence: str
    status: str
    compiled_on: str


class Fonts:
    regular, semibold, bold, italic = "Helvetica", "Helvetica-Bold", "Helvetica-Bold", "Helvetica-Oblique"
    _registered = False

    @classmethod
    def register(cls, font_dir: Path) -> None:
        if cls._registered:
            return
        files = {"OpenSans": "OpenSans-Regular.ttf", "OpenSans-SemiBold": "OpenSans-SemiBold.ttf", "OpenSans-Bold": "OpenSans-Bold.ttf",
                 "OpenSans-Italic": "OpenSans-Italic.ttf"}
        try:
            for name, file in files.items():
                pdfmetrics.registerFont(TTFont(name, str(Path(font_dir) / file)))
            pdfmetrics.registerFontFamily("OpenSans", normal="OpenSans", bold="OpenSans-Bold", italic="OpenSans-Italic",
                                          boldItalic="OpenSans-Bold")
            cls.regular, cls.semibold, cls.bold, cls.italic = "OpenSans", "OpenSans-SemiBold", "OpenSans-Bold", "OpenSans-Italic"
        except Exception as exc:  # missing or unreadable font files
            log.warning("Open Sans fonts unavailable (%s); using Helvetica", exc)
        cls._registered = True


def esc(text: str | None) -> str:
    text = (text or "").translate(_GLYPHS)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def hexs(color: colors.Color) -> str:
    return "#" + color.hexval()[2:]


class ScoreBar(Flowable):
    def __init__(self, fraction: float, width: float, height: float = 3.2, color: colors.Color = TEAL) -> None:
        super().__init__()
        self.fraction, self.bar_width, self.bar_height, self.color = max(0.0, min(1.0, fraction)), width, height, color

    def wrap(self, available_width, available_height):
        return self.bar_width, self.bar_height + 1

    def draw(self) -> None:
        c = self.canv
        c.setFillColor(colors.HexColor("#E3E8EF"))
        c.roundRect(0, 0, self.bar_width, self.bar_height, 1.4, stroke=0, fill=1)
        if self.fraction > 0:
            c.setFillColor(self.color)
            c.roundRect(0, 0, max(self.bar_height, self.bar_width * self.fraction), self.bar_height, 1.4, stroke=0, fill=1)


class Styles:
    def __init__(self, b: Budget) -> None:
        body = b.body
        small = max(MIN_FONT, body - 0.4)
        self.body = ParagraphStyle("body", fontName=Fonts.regular, fontSize=body, leading=body * 1.27, textColor=INK)
        self.cell = ParagraphStyle("cell", parent=self.body, fontSize=max(MIN_FONT, body - 0.2), leading=max(MIN_FONT, body - 0.2) * 1.22)
        self.cell_head = ParagraphStyle("cell_head", parent=self.cell, fontName=Fonts.bold, textColor=WHITE)
        self.small = ParagraphStyle("small", parent=self.body, fontSize=small, leading=small * 1.25, textColor=MUTED)
        self.section = ParagraphStyle("section", parent=self.body, fontName=Fonts.bold, fontSize=max(7.0, body), leading=max(7.0, body) * 1.2,
                                      textColor=NAVY)
        self.eyebrow = ParagraphStyle("eyebrow", parent=self.body, fontName=Fonts.bold, fontSize=8.2, leading=10, textColor=TEAL)
        self.company = ParagraphStyle("company", parent=self.body, fontName=Fonts.bold, fontSize=15.5, leading=18.5, textColor=NAVY)
        self.score = ParagraphStyle("score", parent=self.body, fontName=Fonts.bold, fontSize=24, leading=31, textColor=NAVY, alignment=TA_CENTER)
        self.center_small = ParagraphStyle("center_small", parent=self.small, alignment=TA_CENTER)
        self.pill = ParagraphStyle("pill", parent=self.body, fontName=Fonts.bold, fontSize=7.4, leading=9, textColor=WHITE, alignment=TA_CENTER)
        self.badge = ParagraphStyle("badge", parent=self.body, fontName=Fonts.bold, fontSize=MIN_FONT + 0.3, leading=8, textColor=WHITE,
                                    alignment=TA_CENTER)
        self.right = ParagraphStyle("right", parent=self.body, alignment=TA_RIGHT)
        self.left = ParagraphStyle("left", parent=self.body, alignment=TA_LEFT)


def P(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


def section(title: str, s: Styles, gap: float) -> Table:
    table = Table([[P(esc(title), s.section)]], colWidths=[None])
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.7, NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), gap),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))
    return table


def boxed(rows: list[list], widths: list[float], extra: list | None = None, pad: float = 2.0) -> Table:
    table = Table(rows, colWidths=widths)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), pad), ("RIGHTPADDING", (0, 0), (-1, -1), pad),
             ("TOPPADDING", (0, 0), (-1, -1), pad * 0.7), ("BOTTOMPADDING", (0, 0), (-1, -1), pad * 0.7)]
    table.setStyle(TableStyle(style + (extra or [])))
    return table


def pill(text: str, color: colors.Color, s: Styles, width: float) -> Table:
    return boxed([[P(esc(text), s.pill)]], [width], [("BACKGROUND", (0, 0), (-1, -1), color), ("ROUNDEDCORNERS", [3, 3, 3, 3]),
                                                    ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.0)])


def two_columns(left: list, right: list, left_width: float, gap: float = COLUMN_GAP) -> Table:
    right_width = CONTENT_W - left_width - gap
    table = Table([[left, "", right]], colWidths=[left_width, gap, right_width])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return table


def _slides(slides, t: TemplateSlots | None) -> str:
    return t.slide if t else slide_ref(slides)


# -----------------------------------------------------------------------------------------------------------
# Sections
# -----------------------------------------------------------------------------------------------------------

def header(a: TractionAnalysis, s: Styles, t: TemplateSlots | None = None) -> Table:
    company = t.company if t else company_display_name(a.company, a.document.filename)
    meta = []
    for label, point in (("Sector", a.company.sector), ("Stage", a.company.stage), ("Raise", a.company.raise_amount)):
        inferred = " (inferred)" if point.provided and point.excerpt and "inference" in point.excerpt else ""
        value = shorten(point.value, 30 if inferred else 36) + inferred if point.provided else NOT_DISCLOSED
        meta.append(f"<font name='{Fonts.semibold}' color='{hexs(MUTED)}'>{label}:</font> {esc(value)}")
    model = a.company.business_model.value if a.company.business_model.provided else NOT_DISCLOSED
    engine = t.engine if t else ("Claude (" + (a.engine.model or "") + ")" if a.engine.name == "llm" else "rules")
    slide_count = t.slide_count if t else str(a.document.slide_count)
    source = (f"Source: {esc(shorten(a.document.filename, 46))} · {slide_count} slides · model: {esc(model)} · engine: {esc(engine)}")
    left = [P(REPORT_TITLE, s.eyebrow), P(esc(shorten(company, 46)), s.company), P(" · ".join(meta), s.small), P(source, s.small)]

    conclusion = a.assessment.conclusion
    score = t.score if t else str(a.score.total)
    score_cell = [P(f"{esc(score)}<font size='9' color='{hexs(MUTED)}'>/100</font>", s.score), P("TRACTION CREDIBILITY", s.center_small)]
    verdict_cell = [pill(t.conclusion if t else conclusion.value, NAVY if t else CONCLUSION_COLORS[conclusion], s, 138), Spacer(1, 3),
                    P(f"<font name='{Fonts.semibold}'>Commercial stage:</font> {esc(t.stage if t else a.score.stage.value)}", s.small)]
    panel = boxed([[score_cell, verdict_cell]], [78, 146],
                  [("BOX", (0, 0), (-1, -1), 0.6, RULE), ("BACKGROUND", (0, 0), (-1, -1), SOFT), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                   ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 5),
                   ("LINEAFTER", (0, 0), (0, 0), 0.6, RULE)])
    table = Table([[left, panel]], colWidths=[CONTENT_W - 230, 230])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return table


def credibility_strip(a: TractionAnalysis, s: Styles, t: TemplateSlots | None = None) -> Table:
    width = CONTENT_W / len(a.score.components)
    cells = []
    for component in a.score.components:
        ratio = 0.0 if t else (component.score / component.max_score if component.max_score else 0)
        color = RED if ratio < 0.34 else AMBER if ratio < 0.67 else GREEN
        score = t.component_score if t else str(component.score)
        cells.append([P(f"{esc(COMPONENT_SHORT.get(component.key, component.name))} "
                        f"<font name='{Fonts.bold}' color='{hexs(NAVY)}'>{esc(score)}</font>/{component.max_score}", s.small),
                      ScoreBar(ratio, width - 10, color=color)])
    return boxed([cells], [width] * len(cells), [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                                 ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)])


def claims_column(a: TractionAnalysis, s: Styles, b: Budget, t: TemplateSlots | None = None) -> list:
    items = []
    headline = [a.claim(cid) for cid in a.assessment.headline_claim_ids]
    for number, claim in enumerate([c for c in headline if c][: b.claims], start=1):
        items.append(P(f"<font name='{Fonts.bold}'>{number}.</font> “{esc(shorten(claim.claim, b.claim_chars))}” "
                       f"<font color='{hexs(MUTED)}'>{_slides([claim.slide], t)}</font>", s.body))
    if not items:
        items.append(P("No identifiable traction claims were found in the deck text.", s.body))
    return items


def evidence_column(a: TractionAnalysis, s: Styles, b: Budget, width: float) -> list:
    rows = []
    badge_styles = []
    empty = []
    for bucket in a.assessment.evidence_shows:
        if not bucket.claim_ids and bucket.key != "paying":
            empty.append(bucket.label.split(",")[0].split(" & ")[0])
            continue
        level = bucket.levels[0]
        badge_styles.append(("BACKGROUND", (0, len(rows)), (0, len(rows)), colors.HexColor(LEVEL_COLORS[level])))
        rows.append([P(f"L{level}", s.badge),
                     P(f"<font name='{Fonts.semibold}'>{esc(bucket.label)}:</font> {esc(shorten(bucket.summary, b.cell_chars + 30))}", s.cell)])
    table = boxed(rows, [17, width - 17], [("LEFTPADDING", (0, 0), (-1, -1), 2.5), ("TOPPADDING", (0, 0), (-1, -1), 1.6),
                                            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6), ("VALIGN", (0, 0), (0, -1), "MIDDLE"),
                                            ("LINEBELOW", (1, 0), (1, -2), 0.3, RULE)] + badge_styles)
    content: list = [table]
    if empty:
        content.append(P(f"Not claimed: {esc(', '.join(empty))}.", s.small))
    return content


def _evidence_text(claim: TractionClaim, b: Budget) -> str:
    parts = []
    if claim.misleading_terminology and claim.terminology_note:
        parts.append(claim.terminology_note)
    corroborating = sorted({e.slide for e in claim.supporting_evidence if e.relation == "corroborates" and e.slide != claim.slide})
    if corroborating:
        parts.append(f"Corroborated {slide_ref(corroborating)}")
    elif any(e.relation == "corroborates" for e in claim.supporting_evidence):
        parts.append("Reconciles with deck figures")
    parts.append(f"Dated: {claim.time_period}" if claim.time_period != NOT_DISCLOSED else "Undated")
    if claim.counterparties:
        parts.append("Named: " + ", ".join(claim.counterparties[:2]) + (f" +{len(claim.counterparties) - 2}" if len(claim.counterparties) > 2 else ""))
    if claim.terminology_note and not claim.misleading_terminology:
        parts.append(claim.terminology_note)
    elif claim.assumptions and not claim.misleading_terminology:
        parts.append("Assumption: " + claim.assumptions[0])
    return shorten("; ".join(parts), b.cell_chars)


def breakdown_table(a: TractionAnalysis, s: Styles, b: Budget, t: TemplateSlots | None = None) -> Table:
    ordered = [a.claim(cid) for cid in a.assessment.headline_claim_ids]
    chosen = [c for c in ordered if c]

    def kind(c: TractionClaim) -> tuple:
        return c.metric, c.category, bool(c.counterparties)

    for claim in sorted(a.claims, key=lambda c: -c.materiality):
        if len(chosen) >= b.rows:
            break
        if claim not in chosen and not any(kind(o) == kind(claim) for o in chosen):
            chosen.append(claim)
    chosen = chosen[: b.rows]
    head = [P(h, s.cell_head) for h in BREAKDOWN_COLUMNS]
    rows = [head]
    for claim in chosen:
        if t:
            classification = f"<font name='{Fonts.bold}'>{esc(t.level)}</font> {esc(t.category)}<br/><font color='{hexs(RED)}'>{esc(t.overstated)}</font>"
            evidence, confidence = t.evidence, f"<font name='{Fonts.semibold}'>{esc(t.confidence)}</font>"
        else:
            level_color = LEVEL_COLORS[claim.evidence_level]
            classification = (f"<font name='{Fonts.bold}' color='{level_color}'>L{claim.evidence_level}</font> "
                              f"{esc(SHORT_CATEGORY_LABELS[claim.category])}")
            if claim.misleading_terminology:
                classification += f"<br/><font color='{hexs(RED)}'>Overstated wording</font>"
            evidence = _evidence_text(claim, b)
            confidence = f"<font name='{Fonts.semibold}' color='{CONFIDENCE_COLORS[claim.confidence]}'>{claim.confidence.value}</font>"
        rows.append([P(esc(shorten(display_metric(claim), 30)), s.cell),
                     P(f"<font name='{Fonts.semibold}'>{esc(claim.value_text or '—')}</font> "
                       f"<font color='{hexs(MUTED)}'>{esc(shorten(claim.claim, b.cell_chars - 20))} ({_slides([claim.slide], t)})</font>", s.cell),
                     P(esc(evidence), s.cell), P(classification, s.cell), P(confidence, s.cell)])
    if len(rows) == 1:
        rows.append([P("—", s.cell), P("No traction claims identified", s.cell), P(NOT_DISCLOSED, s.cell), P("—", s.cell), P("—", s.cell)])
    return boxed(rows, BREAKDOWN_WIDTHS, [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("LINEBELOW", (0, 1), (-1, -1), 0.35, RULE),
                                          ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, SOFT]), ("TOPPADDING", (0, 0), (-1, -1), 1.8),
                                          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0)])


def findings_column(a: TractionAnalysis, s: Styles, b: Budget) -> list:
    return [P(f"<font color='{hexs(TEAL)}'>•</font> {esc(shorten(f, b.finding_chars))}", s.body) for f in a.assessment.key_findings[: b.findings]] \
        or [P("No findings.", s.body)]


def flags_column(a: TractionAnalysis, s: Styles, b: Budget, t: TemplateSlots | None = None) -> list:
    items = []
    for issue_id in a.assessment.priority_issue_ids[: b.flags]:
        issue = a.issue(issue_id)
        if not issue:
            continue
        color = RED if (t or issue.status == IssueStatus.RED_FLAG) else AMBER
        status = t.status if t else issue.status.value
        items.append(P(f"<font name='{Fonts.bold}' color='{hexs(color)}'>{esc(status)}</font> {esc(shorten(issue.title, b.flag_chars))} "
                       f"<font color='{hexs(MUTED)}'>{_slides(issue.slides, t)}</font>", s.body))
    if not items:
        clear = [i for i in a.consistency_issues if i.status == IssueStatus.CLEAR]
        items.append(P(f"<font name='{Fonts.bold}' color='{hexs(GREEN)}'>CLEAR</font> No red flags or verification items identified.", s.body))
        for issue in clear[:2]:
            items.append(P(f"<font name='{Fonts.bold}' color='{hexs(GREEN)}'>CLEAR</font> {esc(shorten(issue.title, b.flag_chars))}", s.body))
    return items


def questions_block(a: TractionAnalysis, s: Styles, b: Budget) -> list:
    return [P(f"<font name='{Fonts.bold}'>{q.rank}.</font> {esc(shorten(q.question, b.question_chars))}", s.body) for q in a.diligence_questions]


def bottom_line(a: TractionAnalysis, s: Styles, t: TemplateSlots | None = None) -> Table:
    color = NAVY if t else CONCLUSION_COLORS[a.assessment.conclusion]
    conclusion = t.conclusion if t else a.assessment.conclusion.value
    text = f"<font name='{Fonts.bold}' color='{hexs(color)}'>{esc(conclusion)}.</font> {esc(a.assessment.bottom_line)}"
    return boxed([[P(text, s.body)]], [CONTENT_W], [("BACKGROUND", (0, 0), (-1, -1), SOFT), ("LINEBEFORE", (0, 0), (0, -1), 2.6, color),
                                                    ("LEFTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5)])


def compose(a: TractionAnalysis, b: Budget, t: TemplateSlots | None = None) -> list[Flowable]:
    s = Styles(b)
    right_w = CONTENT_W - LEFT_COLUMN_W - COLUMN_GAP
    titles = SECTION_TITLES
    story: list[Flowable] = [header(a, s, t), Spacer(1, b.gap), section(titles[0], s, 0), Spacer(1, 2.5), credibility_strip(a, s, t),
                             Spacer(1, 1.5), P(esc(a.assessment.rationale), s.body)]
    story.append(two_columns([section(titles[1], s, b.gap), Spacer(1, 2)] + claims_column(a, s, b, t),
                             [section(titles[2], s, b.gap), Spacer(1, 2)] + evidence_column(a, s, b, right_w), LEFT_COLUMN_W))
    story += [section(titles[3], s, b.gap), Spacer(1, 2.5), breakdown_table(a, s, b, t)]
    story.append(two_columns([section(titles[4], s, b.gap), Spacer(1, 2)] + findings_column(a, s, b),
                             [section(titles[5], s, b.gap), Spacer(1, 2)] + flags_column(a, s, b, t), LEFT_COLUMN_W))
    story += [section(titles[6], s, b.gap), Spacer(1, 2)] + questions_block(a, s, b)
    story += [section(titles[7], s, b.gap), Spacer(1, 2.5), bottom_line(a, s, t)]
    return story


def measure(story: list[Flowable]) -> float:
    return sum(flowable.wrap(CONTENT_W, FRAME_H)[1] for flowable in story)


def draw_footer(pdf: rl_canvas.Canvas, a: TractionAnalysis, settings: Settings, t: TemplateSlots | None = None) -> None:
    analysis_date = a.generated_at.date()
    compiled = t.compiled_on if t else f"{analysis_date:%B} {analysis_date.day}, {analysis_date.year}"
    text = f"{CONFIDENTIAL_LINE}      Traction Validation Review      1      Compiled on {compiled} by TEN Capital Network"
    font, size = Fonts.regular, 7
    logo_w, logo_h, gap = 48.0, 17.9, 6.0
    logo = settings.logo_path if Path(settings.logo_path).is_file() else None
    text_w = pdfmetrics.stringWidth(text, font, size)
    total = text_w + (gap + logo_w if logo else 0)
    x = (PAGE_W - total) / 2
    pdf.setStrokeColor(RULE)
    pdf.setLineWidth(0.5)
    pdf.line(MARGIN_X, FRAME_BOTTOM - 7, PAGE_W - MARGIN_X, FRAME_BOTTOM - 7)
    pdf.setFont(font, size)
    pdf.setFillColor(MUTED)
    pdf.drawString(x, FOOTER_BASELINE, text)
    if logo:
        pdf.drawImage(str(logo), x + text_w + gap, FOOTER_BASELINE - 6.2, width=logo_w, height=logo_h, mask="auto", preserveAspectRatio=True)


def generate_pdf(analysis: TractionAnalysis, path: Path, settings: Settings, template: TemplateSlots | None = None) -> RenderResult:
    from traction_validation.reports.pdf_qc import run_pdf_checks

    Fonts.register(settings.font_dir)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    last_error = ""
    company = template.company if template else company_display_name(analysis.company, analysis.document.filename)
    for level, budget in enumerate(BUDGETS):
        story = compose(analysis, budget, template)
        height = measure(story)
        if height > FRAME_H:
            last_error = f"content height {height:.0f}pt exceeds frame {FRAME_H:.0f}pt"
            log.debug("Budget %d overflows (%.0f > %.0f pt)", level, height, FRAME_H)
            continue
        pdf = rl_canvas.Canvas(str(path), pagesize=letter, pageCompression=1)
        pdf.setTitle(f"Traction Validation Review — {company}" + (" (template)" if template else ""))
        pdf.setAuthor("TEN Capital Network")
        pdf.setSubject("Traction validation review")
        pdf.setCreator("traction_validation")
        frame = Frame(MARGIN_X, FRAME_BOTTOM, CONTENT_W, FRAME_H, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, showBoundary=0)
        remaining = compose(analysis, budget, template)
        frame.addFromList(remaining, pdf)
        if remaining:
            last_error = f"{len(remaining)} block(s) did not fit"
            continue
        draw_footer(pdf, analysis, settings, template)
        pdf.showPage()
        pdf.save()
        checks = run_pdf_checks(path, min_font_size=MIN_FONT)
        failed = [c for c in checks if not c.passed]
        if failed and level < len(BUDGETS) - 1:
            last_error = "; ".join(c.details for c in failed)
            log.info("Budget %d failed checks (%s); retrying tighter", level, last_error)
            continue
        checks.insert(0, QCCheck(name="Adaptive text budget", passed=True,
                                 details=f"Level {level} of {len(BUDGETS) - 1}: body {budget.body} pt; {height:.0f} of {FRAME_H:.0f} pt used."))
        log.info("Report rendered at budget %d (body %.1f pt, %.0f of %.0f pt)", level, budget.body, height, FRAME_H)
        return RenderResult(checks=checks, level=level, path=path)
    raise LayoutError(f"Could not fit the report on one page: {last_error}")


__all__ = ["generate_pdf", "LayoutError", "RenderResult", "TemplateSlots", "BUDGETS", "SECTION_TITLES", "BREAKDOWN_COLUMNS",
           "COMPONENT_SHORT", "CONFIDENTIAL_LINE", "claim_brief"]
