from decimal import Decimal
from itertools import pairwise

import pytest

from backend.services.dashboard import get_dashboard, percentage


def test_demo_totals_reconcile():
    data = get_dashboard("1y")
    values = {metric.key: metric.value for metric in data.metrics}
    current = data.cash_flow[-1]

    assert values["net_worth"] == values["assets"] - values["liabilities"]
    assert data.capital.points[-1].value == values["net_worth"]
    assert 0 < values["liquid"] < values["assets"]
    assert sum(value.amount for value in data.asset_categories) == values["assets"]
    assert sum(value.amount for value in data.asset_currencies) == values["assets"]
    assert sum(value.amount for value in data.passive_sources) == current.passive_income
    assert (values["income"], values["expenses"], values["passive"]) == (
        current.income,
        current.expenses,
        current.passive_income,
    )
    assert values["savings"] == percentage(
        current.income - current.expenses, current.income
    )
    assert all(
        goal.progress == percentage(goal.saved, goal.target) for goal in data.goals
    )


@pytest.mark.parametrize(
    "period, expected_start",
    [
        ("1m", "2026-09-30"),
        ("3m", "2026-07-31"),
        ("6m", "2026-04-30"),
        ("1y", "2025-10-31"),
        ("3y", "2023-10-31"),
        ("all", "2022-11-30"),
    ],
)
def test_capital_periods(period, expected_start):
    data = get_dashboard(period)
    points = data.capital.points
    assert data.capital.start.isoformat() == expected_start
    assert data.capital.start == points[0].date
    assert data.capital.end == points[-1].date == data.as_of
    assert data.capital.change == points[-1].value - points[0].value
    assert all(left.date < right.date for left, right in pairwise(points))


def test_decimal_rounding():
    assert percentage(12345, 100000) == Decimal("12.3")
    assert percentage(12350, 100000) == Decimal("12.4")
    assert percentage(-12350, 100000) == Decimal("-12.4")


def test_short_period_marks_only_calculated_points():
    monthly_anchors = {point.date for point in get_dashboard("1y").capital.points}
    for period in ("1m", "3m"):
        points = get_dashboard(period).capital.points
        assert any(point.interpolated for point in points)
        assert all(
            point.interpolated == (point.date not in monthly_anchors)
            for point in points
        )
    assert not any(point.interpolated for point in get_dashboard("all").capital.points)
