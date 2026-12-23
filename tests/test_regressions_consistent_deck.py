"""Regressions from a consistent agtech test deck that was scored 23/100 and "Traction appears overstated".

The deck's ARR ($640,000), paying-customer count (42 farms), pricing ($15,200 average contract) and retention (121% NRR)
agree with each other. Market sizing (SOM "$19M ARR"), last year's ARR, a breakeven target, labeled forecast columns and
future milestones must not be read as conflicting claims about current ARR.
"""

from __future__ import annotations

import pytest

from traction_validation.analysis.numbers import find_money
from traction_validation.models.schemas import Conclusion, IssueStatus
from traction_validation.pipeline import build_analysis

from tests.conftest import TODAY, make_deck, rules_settings
from tests.test_llm_engine import FakeClient, claim, field, llm_settings

# Text as PDF extraction returns it (the financials table has no ruling lines, so it arrives as loose lines).
DECK = (
    ("BrightFurrow Analytics", ["Seed round, 2026", "Crop-yield forecasting for mid-size grain farms",
                                "Raising $3.0M on a SAFE at a $15M post-money cap"]),
    ("Mid-size grain farms buy inputs based on last year's yields", [
        "Mid-size grain farms buy inputs based on last year's yields $60,000",
        "Fertilizer a 2,000-acre farm over-buys in a typical season"]),
    ("Traction: ARR tripled in a year to $640,000", [
        "Traction: ARR tripled in a year to $640,000", "Annual recurring revenue", "$640,000", "42 paying farms",
        "150,000 acres in Texas, Oklahoma and Kansas.", "$210,000", "121% net revenue retention",
        "Logo churn was 4% over the last 12 months.", "Jun 30, 2025 Jun 30, 2026"]),
    ("Business model: a per-acre subscription, paid yearly", [
        "Average annual contract $15,200", "Business model: a per-acre subscription, paid yearly $4.25",
        "Per acre, per year, billed annually", "Customer acquisition cost $9,800"]),
    ("Market: a $408M opportunity on mid-size grain farms", [
        "Market: a $408M opportunity on mid-size grain farms", "$1.3B", "TAM: 310M US row-crop acres x $4.25 per acre", "$408M",
        "SAM: 96M acres on grain farms of 500 to 5,000 acres x $4.25", "$19M ARR", "SOM: 4.5M acres within five years x $4.25"]),
    ("Financials: breakeven at about $2.6M ARR", [
        "Financials: breakeven at about $2.6M ARR", "Measure 2025 2026 2027 forecast 2028 forecast",
        "Revenue, fiscal year $160,000 $430,000 (estimate) Not forecast Not forecast", "ARR $210,000 (Jun 30)", "$640,000 (Jun 30)",
        "$1.4M (year end)", "$3.2M (year end)", "$95,000", "Monthly burn today 9 months"]),
    ("The ask: $3.0M to reach Series A", ["Takes the company to Series A at $2.5M+ ARR.", "24 months of runway"]),
    ("Milestones: $1.4M ARR in 2027, Series A in 2028", ["65 farms", "$1.4M ARR", "Series A", "$3.2M ARR", "Raised at $2.5M+ ARR."]),
)


def analyze():
    return build_analysis(make_deck(*DECK), rules_settings(), today=TODAY)


@pytest.mark.parametrize("text, value", [
    ("$640,000ARR", 640_000), ("$640,000Annual recurring revenue", 640_000), ("$640 000 ARR", 640_000), ("$640,000.", 640_000),
    ("$1.2MARR", 1_200_000), ("$5 more customers", 5), ("$3 by 2028", 3), ("$2.5M+ ARR", 2_500_000), ("$4.25 per acre", 4.25),
])
def test_money_is_never_truncated(text, value):
    assert find_money(text)[0].value == pytest.approx(value)


def test_consistent_deck_is_not_called_overstated():
    a = analyze()
    red = [i for i in a.consistency_issues if i.status == IssueStatus.RED_FLAG]
    assert not red, [i.title for i in red]
    assert a.assessment.conclusion in {Conclusion.MOSTLY_SUBSTANTIATED, Conclusion.SUBSTANTIATED}
    assert a.score.total >= 60


def test_market_forecasts_and_prior_year_are_not_current_arr():
    a = analyze()
    values = {c.money_value for c in a.claims if c.metric in {"arr", "mrr", "revenue"}}
    assert not values & {19_000_000, 2_600_000, 1_400_000, 3_200_000, 2_500_000, 408_000_000, 430_000}
    arr_2025 = next(c for c in a.claims if c.metric == "arr" and c.money_value == 210_000)
    assert "2025" in arr_2025.time_period  # last year's ARR keeps its column's period
    assert not [i for i in a.consistency_issues if i.check == "Different revenue figures" and i.status != IssueStatus.CLEAR]
    assert any(f.value_text in {"$1.4M", "$3.2M"} for f in a.forecasts)


def test_paying_farms_and_reconciliation():
    a = analyze()
    farms = [c for c in a.claims if c.metric == "paying_customers" and c.count_value == 42]
    assert farms and farms[0].evidence_level == 5
    assert a.customer_evidence.paying_customer_count == 42
    assert [i for i in a.consistency_issues if i.check == "ARR reconciliation" and i.status == IssueStatus.CLEAR]
    assert not [c for c in a.claims if c.metric == "customers" and c.unit == "usd"]  # "$60K customers" / CAC are not customer counts


def test_strengths_name_customers_and_retention():
    a = analyze()
    text = " ".join(a.assessment.strengths)
    assert "42 paying farms" in text
    assert "121% net revenue retention" in text
    assert "$640K ARR" in text


def test_claude_market_and_milestone_quotes_are_not_traction():
    payload = {
        "company_name": field("BrightFurrow Analytics", 1, "BrightFurrow Analytics"), "sector": "Agtech",
        "stage": field(None, None, None), "raise_amount": field(None, None, None),
        "claims": [
            claim("$19M ARR", 5, "arr", "recurring_paying_customers", 5),
            claim("$1.4M ARR", 8, "arr", "recurring_paying_customers", 5),
            claim("42 paying farms", 3, "paying_customers", "recurring_paying_customers", 5),
            claim("121% net revenue retention", 3, "revenue_retention", "recurring_paying_customers", 5),
        ],
    }
    a = build_analysis(make_deck(*DECK), llm_settings(), today=TODAY, llm_client=FakeClient(payload))
    assert not {19_000_000, 1_400_000} & {c.money_value for c in a.claims}
    assert not [i for i in a.consistency_issues if i.status == IssueStatus.RED_FLAG]
    assert any(c.metric == "paying_customers" and c.count_value == 42 for c in a.claims)
