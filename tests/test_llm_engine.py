"""Claude layer: verification, guardrail caps and fallback behaviour, with a fake Anthropic client."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from traction_validation.analysis.llm_engine import OUTPUT_SCHEMA
from traction_validation.models.schemas import ClaimCategory as C
from traction_validation.pipeline import PipelineError, build_analysis

from tests.conftest import TODAY, make_deck, rules_settings


class FakeStream:
    def __init__(self, text: str, calls: list) -> None:
        self.text, self.calls = text, calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return SimpleNamespace(stop_reason="end_turn", model="claude-opus-5", content=[SimpleNamespace(type="text", text=self.text)],
                               usage=SimpleNamespace(input_tokens=100, output_tokens=50))


class FakeClient:
    def __init__(self, payload: dict) -> None:
        self.calls: list[dict] = []
        text = json.dumps(payload)
        client = self

        class Messages:
            def stream(self, **kwargs):
                client.calls.append(kwargs)
                return FakeStream(text, client.calls)

        self.beta = SimpleNamespace(messages=Messages())


def field(value=None, slide=None, quote=None):
    return {"value": value, "slide": slide, "quote": quote}


def claim(quote, slide, metric, category, level, forecast=False, payment="not_stated", names=None):
    return {"quote": quote, "slide": slide, "metric": metric, "category": category, "evidence_level": level, "is_forecast": forecast,
            "payment_status": payment, "counterparties": names or [], "rationale": "test"}


DECK = (
    ("Acme Robotics", ["Warehouse picking robots", "Series A"]),
    ("Traction", ["Deployed across the Harbor Foods network", "Two LOIs signed with regional grocers"]),
    ("Plan", ["We expect $3M in bookings next year"]),
)


def llm_settings():
    return rules_settings().with_overrides(engine="llm", llm_server_fallbacks=True)


def test_verified_claims_are_added_and_guardrails_cap_levels():
    payload = {
        "company_name": field("Acme Robotics", 1, "Acme Robotics"), "sector": "Robotics", "stage": field("Series A", 1, "Series A"),
        "raise_amount": field(None, None, None),
        "claims": [
            claim("Two LOIs signed with regional grocers", 2, "lois", "recurring_paying_customers", 5),        # over-claimed: capped
            claim("Deployed across the Harbor Foods network", 2, "usage", "usage_engagement", 3, names=["Harbor Foods"]),
            claim("$4M ARR from 30 customers", 2, "arr", "recurring_paying_customers", 5),                    # quote not in deck
            claim("We expect $3M in bookings next year", 3, "bookings", "purchase_order", 4, forecast=True),  # forecast
        ],
    }
    client = FakeClient(payload)
    a = build_analysis(make_deck(*DECK), llm_settings(), today=TODAY, llm_client=client)
    assert a.engine.name == "llm"
    assert all(c.value != 4_000_000 for c in a.claims)
    loi = next(c for c in a.claims if c.metric == "lois")
    assert loi.category == C.LOI_MOU and loi.evidence_level == 2
    usage = next(c for c in a.claims if c.metric == "usage")
    assert usage.evidence_level == 3 and usage.counterparties == ["Harbor Foods"] and usage.source in {"llm", "rules+llm"}
    assert any("bookings" in f.excerpt for f in a.forecasts)
    assert a.company.stage.value == "Series A"
    request = client.calls[0]
    assert request["model"] == "claude-opus-5" and request["thinking"] == {"type": "adaptive"}
    assert request["output_config"]["format"]["schema"] == OUTPUT_SCHEMA
    assert request["fallbacks"] == "default"


def test_more_conservative_claude_classification_is_accepted():
    deck = (("Traction", ["Customers include Harbor Foods", "Warehouse robots that pick grocery orders twice as fast"]),)
    payload = {"company_name": field(), "sector": None, "stage": field(), "raise_amount": field(),
               "claims": [claim("Customers include Harbor Foods", 1, "logos", "unqualified_pipeline", 1, names=["Harbor Foods"])]}
    a = build_analysis(make_deck(*deck), llm_settings(), today=TODAY, llm_client=FakeClient(payload))
    logo = next(c for c in a.claims if c.metric == "logos")
    assert logo.evidence_level == 0  # rules level (0) is already lower; never raised


def test_slide_number_is_corrected_when_quote_is_unique():
    payload = {"company_name": field(), "sector": None, "stage": field(), "raise_amount": field(),
               "claims": [claim("Two LOIs signed with regional grocers", 3, "lois", "loi_mou", 2)]}
    a = build_analysis(make_deck(*DECK), llm_settings(), today=TODAY, llm_client=FakeClient(payload))
    assert next(c for c in a.claims if c.metric == "lois").slide == 2


def test_schema_is_strict():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(OUTPUT_SCHEMA)


class BrokenClient:
    def __init__(self):
        class Messages:
            def stream(self, **kwargs):
                import anthropic
                import httpx

                raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))

        self.beta = SimpleNamespace(messages=Messages())


def test_auto_falls_back_to_rules_and_llm_mode_fails(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    auto = rules_settings().with_overrides(engine="auto")
    a = build_analysis(make_deck(*DECK), auto, today=TODAY, llm_client=BrokenClient())
    assert a.engine.name == "rules" and any("Claude engine unavailable" in w for w in a.warnings)
    with pytest.raises(PipelineError):
        build_analysis(make_deck(*DECK), llm_settings(), today=TODAY, llm_client=BrokenClient())
