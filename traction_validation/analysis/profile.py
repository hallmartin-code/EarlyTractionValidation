"""Company profile (name, sector, stage, raise) and business-model detection, each with slide provenance."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from traction_validation.analysis import lexicon as lx
from traction_validation.analysis.numbers import find_money, fmt_money
from traction_validation.extractors.base import DeckDocument
from traction_validation.models.schemas import CompanyProfile, DataPoint
from traction_validation.utils.text import excerpt_of, shorten

_PRIOR_FUNDING_RE = re.compile(r"\b(?:raised|previously|to\s+date|prior|total\s+funding|backed\s+by)\b", re.I)
_INSTRUMENT_RE = re.compile(r"\b(SAFE|post-money\s+SAFE|convertible\s+notes?|priced\s+(?:equity\s+)?round|preferred\s+equity|equity)\b", re.I)
_MARKETPLACE_RE = re.compile(r"\b(?:marketplace|two-sided|take\s+rate|GMV|buyers\s+and\s+sellers)\b", re.I)
_B2B_RE = re.compile(r"\b(?:B2B|enterprise|SaaS|businesses|companies|hospitals|health\s+systems|clinics|schools|districts|retailers|brands"
                     r"|manufacturers|fleets|carriers|CFOs?|procurement|IT\s+teams|employers|organi[sz]ations)\b", re.I)
_B2C_RE = re.compile(r"\b(?:B2C|D2C|DTC|consumers?|shoppers|app\s+store|downloads|households|parents|individuals|members)\b", re.I)
_FILENAME_NOISE = re.compile(r"\b(?:pitch|deck|investor|presentation|final|draft|copy|confidential|series\s*[a-e]|seed|pre-?seed|v\d+(?:\.\d+)*"
                             r"|\d{4}|\d{1,2}|[a-z]{3}\d{2})\b", re.I)


@dataclass
class BusinessModel:
    recurring_hits: int = 0
    transactional_hits: int = 0
    recurring_slides: list[int] = field(default_factory=list)
    transactional_slides: list[int] = field(default_factory=list)
    marketplace: bool = False
    b2b_hits: int = 0
    b2c_hits: int = 0

    @property
    def primary(self) -> str:
        if self.recurring_hits >= 2 and self.recurring_hits >= 1.5 * self.transactional_hits:
            return "recurring"
        if self.transactional_hits >= 2 and self.transactional_hits >= 1.5 * self.recurring_hits:
            return "one_time"
        return "unknown"

    @property
    def evidence_slide(self) -> int | None:
        slides = self.recurring_slides if self.primary == "recurring" else self.transactional_slides
        return slides[0] if slides else None

    @property
    def description(self) -> str:
        audience = "B2B" if self.b2b_hits > self.b2c_hits * 1.3 else "B2C" if self.b2c_hits > self.b2b_hits * 1.3 else ""
        kind = {"recurring": "subscription / recurring", "one_time": "transactional / one-time"}.get(self.primary, "")
        parts = [p for p in (audience, "marketplace" if self.marketplace else "", kind) if p]
        return " ".join(parts) if parts else "NOT DISCLOSED"


def detect_business_model(deck: DeckDocument) -> BusinessModel:
    model = BusinessModel()
    for slide in deck.slides:
        text = " ".join([slide.title, *slide.statements])
        if lx.SKIP_TITLE_RE.search(slide.title or ""):
            continue
        recurring = len(lx.RECURRING_RE.findall(text))
        transactional = len(lx.TRANSACTIONAL_RE.findall(text))
        model.recurring_hits += recurring
        model.transactional_hits += transactional
        if recurring:
            model.recurring_slides.append(slide.number)
        if transactional:
            model.transactional_slides.append(slide.number)
        model.marketplace = model.marketplace or bool(_MARKETPLACE_RE.search(text))
        model.b2b_hits += len(_B2B_RE.findall(text))
        model.b2c_hits += len(_B2C_RE.findall(text))
    return model


def _company_name(deck: DeckDocument) -> DataPoint:
    first = deck.slides[0] if deck.slides else None
    if first is not None:
        candidates = [first.title, *first.statements[:4]]
        for candidate in candidates:
            text = (candidate or "").strip(" .:|-")
            if not text or lx.GENERIC_TITLE_RE.match(text) or re.search(r"\d{3,}|@|www\.|\.com|https?:", text):
                continue
            words = text.split()
            if 1 <= len(words) <= 5 and len(text) <= 48 and text[0].isupper() and not text.endswith((".", "!", "?")):
                return DataPoint(value=text, slides=[first.number], excerpt=excerpt_of(text))
    stem = _FILENAME_NOISE.sub(" ", Path(deck.filename).stem.replace("_", " ").replace("-", " "))
    stem = re.sub(r"\s+", " ", stem).strip()
    if stem:
        return DataPoint(value=stem if any(c.isupper() for c in stem) else stem.title(), excerpt="(from file name)")
    return DataPoint()


def _sector(deck: DeckDocument) -> DataPoint:
    text = " " + deck.full_text.lower() + " "
    scores: dict[str, int] = {}
    for sector, keywords in lx.SECTOR_KEYWORDS.items():
        scores[sector] = sum(text.count(k) for k in keywords)
    if not scores:
        return DataPoint()
    best = max(scores, key=lambda s: scores[s])
    if scores[best] < 3:
        return DataPoint()
    slides = [s.number for s in deck.slides
              if any(k in (" " + " ".join([s.title, *s.statements]).lower() + " ") for k in lx.SECTOR_KEYWORDS[best])]
    return DataPoint(value=best, slides=slides[:3], excerpt="(keyword inference)")


def _stage_and_raise(deck: DeckDocument) -> tuple[DataPoint, DataPoint]:
    stage, raise_amount = DataPoint(), DataPoint()
    for slide in deck.slides:
        for statement in [slide.title, *slide.statements]:
            if not statement:
                continue
            stage_match = lx.STAGE_RE.search(statement)
            raising = lx.RAISE_RE.search(statement)
            if stage_match and not stage.provided and (raising or re.search(r"\bround\b", statement, re.I) or slide.number <= 2):
                label = re.sub(r"\s+", " ", stage_match.group(1)).strip()
                label = "Pre-Seed" if label.lower().replace("-", "") == "preseed" else label.title().replace("Series ", "Series ")
                label = re.sub(r"Series ([a-e])", lambda m: f"Series {m.group(1).upper()}", label)
                stage = DataPoint(value=label, slides=[slide.number], excerpt=excerpt_of(statement))
            if raising and not raise_amount.provided and not (_PRIOR_FUNDING_RE.search(statement) and not re.search(r"\braising\b", statement, re.I)):
                money = find_money(statement)
                if money:
                    instrument = _INSTRUMENT_RE.search(statement)
                    value = fmt_money(money[0].value) + (f" ({instrument.group(1)})" if instrument else "")
                    raise_amount = DataPoint(value=value, slides=[slide.number], excerpt=excerpt_of(statement))
    return stage, raise_amount


def build_company_profile(deck: DeckDocument, model: BusinessModel) -> CompanyProfile:
    stage, raise_amount = _stage_and_raise(deck)
    slides = sorted(set(model.recurring_slides + model.transactional_slides))[:3]
    business = DataPoint(value=model.description, slides=slides,
                         excerpt="(inferred from pricing and revenue wording)") if model.description != "NOT DISCLOSED" else DataPoint()
    return CompanyProfile(name=_company_name(deck), sector=_sector(deck), stage=stage, raise_amount=raise_amount,
                          business_model=business)


def company_display_name(profile: CompanyProfile, filename: str) -> str:
    return profile.name.value if profile.name.provided else shorten(Path(filename).stem, 40)
