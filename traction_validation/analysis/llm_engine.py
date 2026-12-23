"""Optional Claude layer (engine=llm, or auto with credentials).

Claude reads the slide-tagged deck and proposes traction claims with verbatim quotes, a category and an
evidence level, plus company profile fields. Nothing it returns is trusted as-is:

* a claim is used only if its quote is found verbatim (after normalization) on the cited slide,
  or on exactly one other slide, in which case the slide number is corrected;
* forward-looking quotes are recorded as forecasts, never as traction;
* every claim is re-classified by the rules engine, and Claude's classification is accepted only when
  it is more conservative, or when its level does not exceed the cap that the quote's wording supports
  (`lexical_level_cap`): a quote without payment language can never reach Level 5;
* counterparties are kept only if each name appears in the quote;
* scoring, reconciliation and consistency checks remain deterministic code.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal
from xml.sax.saxutils import escape

from pydantic import BaseModel, ValidationError

from traction_validation.analysis import lexicon as lx
from traction_validation.analysis.claims import ClaimExtraction, apply_level, build_claim, forecast_split, is_context_only, lexical_level_cap
from traction_validation.analysis.numbers import find_money, fmt_money
from traction_validation.analysis.profile import BusinessModel
from traction_validation.analysis.questions import claim_question
from traction_validation.config import Settings
from traction_validation.extractors.base import DeckDocument
from traction_validation.models.schemas import (CATEGORY_LABELS, ClaimCategory, CompanyProfile, DataPoint, ForecastItem, TractionClaim)
from traction_validation.utils.logging_setup import get_logger
from traction_validation.utils.text import excerpt_of, normalize_for_match, shorten

log = get_logger("analysis.llm")

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_DECK_CHARACTERS = 400_000
DEMAND_METRICS = tuple(rule.key for rule in lx.RULES if rule.demand_claim)
CATEGORY_KEYS = tuple(c.value for c in ClaimCategory)
PAYING_DEMAND_BY_CATEGORY = {
    ClaimCategory.RECURRING_PAYING_CUSTOMERS: "YES", ClaimCategory.ONE_TIME_PAYING_CUSTOMERS: "YES", ClaimCategory.PAID_PILOT: "YES",
    ClaimCategory.LOI_MOU: "NO", ClaimCategory.PARTNERSHIP: "NO", ClaimCategory.QUALIFIED_PIPELINE: "NO",
    ClaimCategory.UNQUALIFIED_PIPELINE: "NO", ClaimCategory.USERS: "NO",
}


class LLMEngineError(RuntimeError):
    """The Claude engine could not produce a usable result."""


class LLMProfileField(BaseModel):
    value: str | None
    slide: int | None
    quote: str | None


class LLMClaim(BaseModel):
    quote: str
    slide: int
    metric: Literal[DEMAND_METRICS]  # type: ignore[valid-type]
    category: Literal[CATEGORY_KEYS]  # type: ignore[valid-type]
    evidence_level: int
    is_forecast: bool
    payment_status: Literal["paid", "unpaid", "not_stated"]
    counterparties: list[str]
    rationale: str


class LLMOutput(BaseModel):
    company_name: LLMProfileField
    sector: str | None
    stage: LLMProfileField
    raise_amount: LLMProfileField
    claims: list[LLMClaim]


SYSTEM_PROMPT = """You are a skeptical venture capital diligence analyst. Your job is to find every material traction claim in a startup pitch deck and state what each one actually evidences, not to repeat the founder's story. Software downstream verifies your quotes, applies guardrails, reconciles figures and scores the deck.

For each claim return:
- quote: a verbatim excerpt (one sentence or table row, under 40 words) copied exactly from the slide text, and slide: its slide number. Claims whose quote cannot be found on that slide are discarded.
- metric: the traction metric the quote is about.
- category, one of: recurring_paying_customers, one_time_paying_customers, paid_pilot, unpaid_pilot (also pilots whose payment status is not stated), signed_contract_not_revenue, purchase_order (POs, deposits, pre-orders, bookings), loi_mou, partnership_no_revenue, qualified_pipeline, unqualified_pipeline, users_registrations_downloads, usage_engagement, revenue_unsupported (revenue asserted without a figure or period), other (including logos or 'working with' statements whose relationship is not stated).
- evidence_level: 5 recognized/recurring revenue, paying customers, renewals, repeat purchases or expansion; 4 paid pilots, purchase orders, deposits, bookings or signed contracts awaiting revenue; 3 unpaid pilots, trials or usage by identifiable organizations; 2 LOIs, MOUs, partnerships, waitlists or qualified pipeline; 1 downloads, registrations, meetings, discussions, unqualified pipeline or other interest; 0 a claim whose support cannot be determined.
- is_forecast: true for projections, targets, plans and future-dated figures. payment_status as stated in the deck. counterparties: organization names that appear in the quote. rationale: one short sentence.

Classify by what the evidence proves, never by the label the deck uses: a logo or "customers include" is not a paying customer unless payment is stated; pipeline is not revenue; an LOI is not a contract; a pilot without stated payment is not paying; bookings are not recognized revenue; cumulative users are not active customers. Ignore market-size statistics (TAM/SAM/SOM, even when written as "ARR" or revenue), competitor facts and team biographies. Milestones, targets, breakeven points and figures in forecast or estimate columns are forecasts (is_forecast true). Multi-period tables are read by the software; do not quote a table row as a single current figure. Copy figures exactly, including thousands separators ("$640,000", never "$640"). Also return the company name, sector, funding stage and raise amount with the slide and quote where each is stated (null when not stated)."""


def _strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("title", None)
            node.pop("default", None)
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)
    return schema


OUTPUT_SCHEMA = _strict_schema(LLMOutput)


@dataclass
class LLMEnrichment:
    notes: list[str] = field(default_factory=list)
    added: int = 0
    refined: int = 0
    confirmed: int = 0
    rejected: int = 0


def deck_prompt(deck: DeckDocument) -> str:
    parts = [f'<deck filename="{escape(deck.filename)}" slides="{deck.slide_count}">']
    for slide in deck.slides:
        body = "\n".join(slide.statements) or "[no machine-readable text]"
        notes = ("\n<speaker_notes>\n" + "\n".join(slide.notes) + "\n</speaker_notes>") if slide.notes else ""
        parts.append(f'<slide number="{slide.number}" title="{escape(slide.title, {chr(34): "&quot;"})}">\n{body}{notes}\n</slide>')
    parts.append("</deck>")
    text = "\n".join(parts)
    if len(text) > MAX_DECK_CHARACTERS:
        raise LLMEngineError(f"Deck text ({len(text):,} characters) exceeds the Claude input limit for this tool.")
    return text


def build_client(settings: Settings) -> Any:
    try:
        import anthropic
    except ModuleNotFoundError as exc:
        raise LLMEngineError("The anthropic package is not installed.") from exc
    return anthropic.Anthropic(timeout=settings.llm_timeout_seconds, max_retries=2)


def _request(client: Any, settings: Settings, content: str, use_fallbacks: bool) -> str:
    kwargs: dict[str, Any] = {
        "model": settings.llm_model, "max_tokens": settings.llm_max_tokens,
        "system": [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": content}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": settings.llm_effort, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
    }
    if use_fallbacks:
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default"
    with client.beta.messages.stream(**kwargs) as stream:
        message = stream.get_final_message()
    if message.stop_reason == "refusal":
        raise LLMEngineError("Claude declined to analyze this deck.")
    if message.stop_reason == "max_tokens":
        raise LLMEngineError("Claude output was truncated; raise TV_LLM_MAX_TOKENS.")
    usage = getattr(message, "usage", None)
    log.info("Claude response (model=%s, input_tokens=%s, output_tokens=%s)", getattr(message, "model", None),
             getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None))
    return "".join(block.text for block in message.content if getattr(block, "type", "") == "text")


def parse_output(text: str) -> LLMOutput:
    cleaned = (text or "").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("No JSON object in Claude response.")
    return LLMOutput.model_validate_json(cleaned[start:end + 1])


def call_model(client: Any, settings: Settings, deck: DeckDocument, today: date) -> LLMOutput:
    import anthropic

    content = f"Today's date is {today.isoformat()}.\n\n{deck_prompt(deck)}\n\nReturn every material traction claim and the company profile."
    use_fallbacks = settings.llm_server_fallbacks
    for attempt in range(2):
        try:
            text = _request(client, settings, content, use_fallbacks)
        except anthropic.AuthenticationError as exc:
            raise LLMEngineError("Anthropic authentication failed; check ANTHROPIC_API_KEY.") from exc
        except anthropic.BadRequestError as exc:
            if use_fallbacks and "fallback" in str(exc).lower():
                log.warning("Server-side fallbacks rejected; retrying without them")
                use_fallbacks = False
                continue
            raise LLMEngineError(f"Anthropic rejected the request: {getattr(exc, 'message', exc)}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMEngineError("Anthropic rate limit reached; try again shortly.") from exc
        except anthropic.APIStatusError as exc:
            raise LLMEngineError(f"Anthropic API error ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMEngineError("Could not reach the Anthropic API.") from exc
        try:
            return parse_output(text)
        except (ValidationError, ValueError) as exc:
            log.warning("Claude output failed validation (attempt %d): %s", attempt + 1, shorten(str(exc), 300))
    raise LLMEngineError("Claude output could not be validated.")


def _locate(quote: str, cited: int, deck: DeckDocument) -> int | None:
    slide = deck.slide(cited)
    if slide is not None and slide.contains(quote):
        return cited
    matches = [s.number for s in deck.slides if s.contains(quote)]
    return matches[0] if len(matches) == 1 else None


def _overlaps(a: str, b: str) -> bool:
    na, nb = normalize_for_match(a), normalize_for_match(b)
    if not na or not nb:
        return False
    if na in nb or nb in na:
        return True
    ta, tb = set(na.split()), set(nb.split())
    return len(ta & tb) / max(1, min(len(ta), len(tb))) >= 0.6


def _apply_profile(output: LLMOutput, profile: CompanyProfile, deck: DeckDocument) -> list[str]:
    applied = []
    for key in ("stage", "raise_amount", "company_name"):
        proposal: LLMProfileField = getattr(output, key)
        target = "name" if key == "company_name" else key
        current: DataPoint = getattr(profile, target)
        if current.provided or not proposal.value or not proposal.quote or proposal.slide is None:
            continue
        slide = _locate(proposal.quote, proposal.slide, deck)
        if slide is None or normalize_for_match(proposal.value) not in normalize_for_match(proposal.quote):
            if key != "raise_amount":
                continue
            money = find_money(proposal.quote)
            if slide is None or not money:
                continue
            proposal.value = fmt_money(money[0].value)
        setattr(profile, target, DataPoint(value=shorten(proposal.value, 60), slides=[slide], excerpt=excerpt_of(proposal.quote)))
        applied.append(target)
    if not profile.sector.provided and output.sector:
        profile.sector = DataPoint(value=shorten(output.sector, 40), excerpt="(Claude inference from deck content)")
        applied.append("sector")
    return applied


def ground(output: LLMOutput, deck: DeckDocument, extraction: ClaimExtraction, profile: CompanyProfile, model: BusinessModel,
           today: date) -> LLMEnrichment:
    result = LLMEnrichment()
    claims = extraction.claims
    applied = _apply_profile(output, profile, deck)
    for proposal in output.claims:
        slide_number = _locate(proposal.quote, proposal.slide, deck)
        if slide_number is None:
            result.rejected += 1
            continue
        slide = deck.slide(slide_number)
        assert slide is not None
        quote = proposal.quote.strip()
        current, _ = forecast_split(quote, slide.title, today)
        if proposal.is_forecast or current is None:
            if not any(f.slide == slide_number and _overlaps(f.excerpt, quote) for f in extraction.forecasts):
                money = find_money(quote)
                extraction.forecasts.append(ForecastItem(slide=slide_number, excerpt=excerpt_of(quote), metric=proposal.metric,
                                                         value_text=fmt_money(money[0].value) if money else None))
            continue
        if is_context_only(quote, slide.title) or lx.SKIP_TITLE_RE.search(slide.title or ""):
            result.rejected += 1  # market sizing ("SOM: $19M ARR"), competitor or team facts are not the company's traction
            continue
        in_notes = not any(_overlaps(quote, s) for s in [slide.title, *slide.statements])
        names = [n for n in proposal.counterparties if normalize_for_match(n) and normalize_for_match(n) in normalize_for_match(quote)]
        candidate = build_claim(claim_id="", text=quote, slide=slide, metric=proposal.metric, model=model, deck=deck, names=names or None,
                                source="llm", in_notes=in_notes)
        if candidate is None:
            result.rejected += 1
            continue
        if candidate.category == ClaimCategory.REVENUE_UNSUPPORTED and lx.RULES_BY_KEY["pricing"].pattern.search(quote):
            result.rejected += 1  # pricing / ACV statements are commercial context, not revenue claims
            continue
        _reconcile_classification(candidate, proposal, quote)
        same_statement = [c for c in claims if c.slide == slide_number and _overlaps(c.claim, quote)]
        existing = next((c for c in claims if c.slide == slide_number and c.metric == candidate.metric
                         and ((c.value is not None and c.value == candidate.value) or _overlaps(c.claim, quote))), None)
        if existing is None:
            twin = next((c for c in same_statement
                         if c.value is None or candidate.value is None or c.value == candidate.value), None)
            if twin is not None:
                # The statement is already captured under another metric: keep the rules claim, never duplicate it.
                twin.source = "rules+llm"
                result.confirmed += 1
                continue
            claims.append(candidate)
            result.added += 1
            continue
        existing.source = "rules+llm"
        for name in names:
            if name not in existing.counterparties:
                existing.counterparties.append(name)
        if candidate.evidence_level < existing.evidence_level:
            apply_level(existing, candidate.category, candidate.evidence_level, candidate.paying_demand, candidate.classification_basis,
                        candidate.terminology_note)
            existing.assumptions.append(f"Classification lowered after Claude review: {shorten(proposal.rationale, 140)}")
            result.refined += 1
        elif candidate.evidence_level > existing.evidence_level and lexical_level_cap(quote) >= max(2, candidate.evidence_level) \
                and not (candidate.evidence_level == 5 and not lx.PAYMENT_RE.search(quote)):
            if existing.value is None and candidate.value is not None:
                existing.value_text, existing.value, existing.unit, existing.count_value = (candidate.value_text, candidate.value,
                                                                                            candidate.unit, candidate.count_value)
            apply_level(existing, candidate.category, candidate.evidence_level, candidate.paying_demand, candidate.classification_basis,
                        candidate.terminology_note)
            existing.assumptions.append(f"Classification raised to Level {candidate.evidence_level} using counterparties verified in the quote; "
                                        f"the wording supports at most Level {lexical_level_cap(quote)}.")
            result.refined += 1
        else:
            result.confirmed += 1

    claims.sort(key=lambda c: (c.slide, c.in_notes))
    for number, claim in enumerate(claims, start=1):
        claim.id = f"C{number:02d}"
        claim.diligence_question = claim_question(claim)
    result.notes.append(f"Claude proposed {len(output.claims)} claim(s): {result.added} added, {result.refined} reclassified more "
                        f"conservatively, {result.confirmed} confirmed, {result.rejected} rejected (quote not found or not a traction claim).")
    if applied:
        result.notes.append(f"Company profile fields verified from Claude: {', '.join(applied)}.")
    return result


def _reconcile_classification(candidate: TractionClaim, proposal: LLMClaim, quote: str) -> None:
    """Accept Claude's category when it is more conservative, or when its level is within the wording cap."""
    proposed = ClaimCategory(proposal.category)
    level = max(0, min(5, proposal.evidence_level))
    if proposed == candidate.category and level == candidate.evidence_level:
        return
    cap = lexical_level_cap(quote)
    paying = PAYING_DEMAND_BY_CATEGORY.get(proposed, "REQUIRES VERIFICATION")
    if proposal.payment_status == "unpaid" and paying == "YES":
        return
    if level < candidate.evidence_level:
        apply_level(candidate, proposed, level, paying, f"Claude: {shorten(proposal.rationale, 90)}")
        candidate.assumptions.append("Claude classified this claim more conservatively than the wording rules; the lower level is used.")
    elif level <= cap and (level == candidate.evidence_level or cap >= 2) and not (level == 5 and not lx.PAYMENT_RE.search(quote)):
        apply_level(candidate, proposed, level, paying, f"Claude: {shorten(proposal.rationale, 90)}")
        candidate.assumptions.append(f"Classification refined by Claude from a verified quote; the wording supports at most Level {cap}.")
    candidate.category_label = CATEGORY_LABELS[candidate.category]


def enrich_with_llm(deck: DeckDocument, extraction: ClaimExtraction, profile: CompanyProfile, model: BusinessModel, settings: Settings,
                    client: Any | None = None, today: date | None = None) -> LLMEnrichment:
    today = today or date.today()
    if deck.text_slide_count == 0:
        raise LLMEngineError("No machine-readable text to send to Claude.")
    output = call_model(client or build_client(settings), settings, deck, today)
    return ground(output, deck, extraction, profile, model, today)


__all__ = ["LLMEngineError", "LLMOutput", "LLMClaim", "enrich_with_llm", "ground", "parse_output", "OUTPUT_SCHEMA", "json", "re"]
