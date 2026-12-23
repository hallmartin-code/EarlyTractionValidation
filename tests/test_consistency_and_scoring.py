"""Revenue reconciliation, cross-slide consistency, scoring and conclusions."""

from __future__ import annotations

from traction_validation.models.schemas import CommercialStage, Conclusion, IssueStatus
from traction_validation.pipeline import build_analysis

from tests.conftest import TODAY, make_deck, rules_settings


def analyze(*slides):
    return build_analysis(make_deck(*slides), rules_settings(), today=TODAY)


def issues(analysis, check, status=None):
    return [i for i in analysis.consistency_issues if i.check == check and (status is None or i.status == status)]


def test_arr_that_does_not_reconcile_is_a_red_flag():
    a = analyze(("Traction", ["$1.2M ARR as of June 2026", "six customers"]),
                ("Pricing", ["Customers pay approximately $50K annually"]))
    red = issues(a, "ARR reconciliation", IssueStatus.RED_FLAG)
    assert red, [i.title for i in a.consistency_issues]
    assert "$300K" in red[0].title and red[0].slides == [1, 2]
    assert a.assessment.conclusion == Conclusion.OVERSTATED
    assert any("reconcile" in q.question for q in a.diligence_questions)


def test_arr_that_reconciles_is_clear():
    a = analyze(("Traction", ["ARR of $2.4M as of June 2026", "48 paying customers as of June 2026"]),
                ("Business Model", ["Average contract value of $50,000 per year"]))
    assert issues(a, "ARR reconciliation", IssueStatus.CLEAR)
    assert not [i for i in a.consistency_issues if i.status == IssueStatus.RED_FLAG]


def test_mrr_and_arr_mismatch():
    a = analyze(("Traction", ["MRR of $50K as of June 2026", "ARR of $1.2M as of June 2026"]))
    assert issues(a, "MRR/ARR reconciliation", IssueStatus.RED_FLAG)


def test_different_revenue_figures():
    a = analyze(("Summary", ["$2.0M ARR"]), ("Traction", ["$3.1M ARR"]))
    assert issues(a, "Different revenue figures", IssueStatus.RED_FLAG)


def test_pilot_organizations_presented_as_customers():
    a = analyze(("Summary", ["Customers include Northwind Legal and Brightline Insurance"]),
                ("Pilots", ["Unpaid pilots with Northwind Legal and Brightline Insurance"]))
    conflict = issues(a, "Counterparty relationship conflict", IssueStatus.RED_FLAG)
    assert conflict and "Northwind Legal" in conflict[0].title


def test_forecast_blended_with_actuals():
    a = analyze(("Revenue", ["Revenue by year"], [["Metric", "2024", "2025", "2027"], ["Revenue", "$150K", "$600K", "$4.8M"]]))
    assert issues(a, "Forecast blended with historical", IssueStatus.RED_FLAG)
    assert all(c.value != 4_800_000 for c in a.claims)  # the future year is never a claim


def test_labeled_projection_is_not_a_flag():
    a = analyze(("Revenue", ["Revenue by year"], [["Metric", "2024", "2025", "2027E"], ["Revenue", "$150K", "$600K", "$4.8M"]]))
    assert issues(a, "Forecast blended with historical", IssueStatus.CLEAR)
    assert not issues(a, "Forecast blended with historical", IssueStatus.RED_FLAG)
    assert not issues(a, "Forecast blended with historical", IssueStatus.VERIFY)


def test_pre_revenue_contradiction():
    a = analyze(("Overview", ["We are pre-revenue"]), ("Traction", ["Revenue of $400K in 2025"]))
    assert issues(a, "Contradictory revenue status", IssueStatus.RED_FLAG)


def test_growth_without_base_and_cumulative_users():
    a = analyze(("Traction", ["Users grew 300% year over year", "50,000 registered users"]))
    assert issues(a, "Growth without starting values")
    assert issues(a, "Cumulative metrics presented as current")


def test_missing_information_is_not_rewarded():
    a = analyze(("Vision", ["The future of logistics"]), ("Momentum", ["Strong interest from enterprise customers"]))
    assert a.score.total <= 10
    assert a.score.stage == CommercialStage.INTEREST
    assert a.assessment.conclusion == Conclusion.INSUFFICIENT
    assert len(a.diligence_questions) == 5
    assert all(c.score == 0 for c in a.score.components if c.key in {"paying_demand", "revenue_quality", "retention"})


def test_score_components_sum_and_bounds(analyses):
    for analysis in analyses.values():
        components = analysis.score.components
        assert [c.max_score for c in components] == [25, 20, 15, 10, 10, 10, 10]
        assert analysis.score.total == sum(c.score for c in components)
        assert all(0 <= c.score <= c.max_score for c in components)
        assert len(analysis.diligence_questions) == 5
