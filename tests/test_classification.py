"""Evidence classification and analytical guardrails."""

from __future__ import annotations

from traction_validation.analysis.claims import lexical_level_cap
from traction_validation.models.schemas import ClaimCategory as C

from tests.conftest import claims_for


def only(claims, metric=None):
    selected = [c for c in claims if metric is None or c.metric == metric]
    assert len(selected) == 1, [(c.metric, c.claim) for c in claims]
    return selected[0]


def test_arr_is_recurring_level_5():
    claim = only(claims_for(("Traction", ["ARR of $1.3M as of July 2026"])))
    assert claim.category == C.RECURRING_PAYING_CUSTOMERS and claim.evidence_level == 5 and claim.paying_demand == "YES"
    assert claim.time_period == "as of July 2026" and claim.slide == 1


def test_logos_are_never_paying_customers():
    claim = only(claims_for(("Traction", ["Customers include Acme Health and Beacon Retail"])))
    assert claim.evidence_level == 0 and claim.paying_demand == "REQUIRES VERIFICATION"
    assert claim.misleading_terminology and claim.counterparties == ["Acme Health", "Beacon Retail"]


def test_loi_is_never_a_contract():
    claim = only(claims_for(("Traction", ["12 signed LOIs representing $2.4M in contracted revenue"])))
    assert claim.category == C.LOI_MOU and claim.evidence_level == 2 and claim.paying_demand == "NO"
    assert claim.misleading_terminology


def test_pilot_without_payment_is_treated_as_unpaid():
    claim = only(claims_for(("Validation", ["Running pilots with 5 hospitals"])))
    assert claim.category == C.UNPAID_PILOT and claim.evidence_level == 3 and claim.paying_demand == "REQUIRES VERIFICATION"


def test_paid_pilot_is_level_4():
    claim = only(claims_for(("Validation", ["3 paid pilots at $25K each"])))
    assert claim.category == C.PAID_PILOT and claim.evidence_level == 4


def test_pipeline_is_never_revenue():
    unqualified = only(claims_for(("Traction", ["$5M revenue pipeline across 40 prospects"])))
    assert unqualified.category == C.UNQUALIFIED_PIPELINE and unqualified.evidence_level == 1 and unqualified.misleading_terminology
    qualified = only(claims_for(("Go-to-Market", ["Qualified pipeline of $1.9M across 62 opportunities"])))
    assert qualified.category == C.QUALIFIED_PIPELINE and qualified.evidence_level == 2


def test_bookings_are_not_recognized_revenue():
    claim = only(claims_for(("Traction", ["$800K in bookings in Q2 2026"])))
    assert claim.category == C.PURCHASE_ORDER and claim.evidence_level == 4 and claim.paying_demand == "REQUIRES VERIFICATION"


def test_registered_users_are_interest_only():
    claim = only(claims_for(("Traction", ["50,000 registered users"])))
    assert claim.category == C.USERS and claim.evidence_level == 1 and claim.paying_demand == "NO"


def test_forecasts_are_not_traction():
    claims = claims_for(("The Ask", ["Raising $4M to reach $5M ARR by 2027"]), ("Plan", ["Revenue will reach $10M in 2028"]))
    assert claims == []


def test_current_figure_kept_when_forecast_follows():
    claim = only(claims_for(("Traction", ["$1.1M ARR today, on track to $2M by year end"])))
    assert claim.value == 1_100_000


def test_undated_revenue_is_unsupported():
    claim = only(claims_for(("Traction", ["Revenue of $500K"])))
    assert claim.category == C.REVENUE_UNSUPPORTED and claim.evidence_level == 0


def test_working_with_is_unspecified_relationship():
    claim = only(claims_for(("Traction", ["Working with 3 Fortune 500 companies"])))
    assert claim.metric == "working_with" and claim.evidence_level == 0 and claim.misleading_terminology


def test_market_and_team_statements_are_ignored():
    claims = claims_for(("Market Opportunity", ["The market is worth $12B with 6,000 hospitals in the US"]),
                        ("Team", ["Our CEO grew revenue to $100M at her last company"]))
    assert claims == []


def test_customer_count_needs_payment_evidence():
    alone = only(claims_for(("Customers", ["40 customers across three states"])))
    assert alone.evidence_level == 0
    with_revenue = claims_for(("Traction", ["$2.4M ARR", "40 customers"]))
    counted = only(with_revenue, "customers")
    assert counted.evidence_level == 5 and counted.assumptions  # the assumption is stated explicitly


def test_pilots_counted_as_customers_are_downgraded():
    claim = only(claims_for(("Traction", ["14 customers, 9 of them in pilot"])))
    assert claim.category == C.UNPAID_PILOT and claim.misleading_terminology


def test_lexical_cap():
    assert lexical_level_cap("12 signed LOIs worth $2M in revenue") == 2
    assert lexical_level_cap("Pilot with Kroger") == 3
    assert lexical_level_cap("$1.2M ARR from 20 paying customers") == 5
    assert lexical_level_cap("Customers include Walmart") == 1
