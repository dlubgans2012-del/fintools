import json
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from itertools import pairwise

from backend.api.schemas import (
    CapitalPoint,
    CapitalSeries,
    CashMonth,
    Dashboard,
    Goal,
    Metric,
    Period,
    Risk,
    Share,
)
from backend.config import ROOT

ASSET_CATEGORIES = {
    "property": "Недвижимость",
    "stocks": "Акции",
    "etf": "ETF",
    "deposits": "Депозиты",
    "bonds": "Облигации",
    "cash": "Денежные средства",
    "other": "Прочее",
}
CURRENCIES = {code: code for code in ("USD", "EUR", "RUB", "UZS", "THB", "VND")}
PASSIVE_SOURCES = {"rent": "Аренда", "dividends": "Дивиденды", "interest": "Проценты"}
PERIOD_MONTHS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "3y": 36}
DAY = timedelta(days=1)


@lru_cache(maxsize=1)
def fixture() -> dict:
    return json.loads((ROOT / "demo" / "portfolio.json").read_text(encoding="utf-8"))


def round_percent(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def percent_ratio(part: int, total: int) -> Decimal:
    if not total:
        return Decimal(0)
    return Decimal(part) * 100 / total


def percentage(part: int, total: int) -> Decimal:
    return round_percent(percent_ratio(part, total))


def money_metric(key: str, value: int, previous: int) -> Metric:
    return Metric(
        key=key,
        value=value,
        unit="usd_minor",
        change=percentage(value - previous, previous),
        change_unit="percent",
    )


def month_end_before(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    year, month = divmod(index, 12)
    return date(year, month + 1, monthrange(year, month + 1)[1])


def capital_series(period: Period, anchors: list[CapitalPoint]) -> CapitalSeries:
    end = anchors[-1].date
    start = (
        anchors[0].date
        if period == "all"
        else month_end_before(end, PERIOD_MONTHS[period])
    )
    points = [point for point in anchors if point.date >= start]
    if period in ("1m", "3m"):
        samples = [points[0]]
        step = 3 if period == "1m" else 7
        for left, right in pairwise(points):
            span = (right.date - left.date).days
            for elapsed in range(step, span, step):
                # Deterministic submonthly demo samples stay between the observed anchors.
                distance = Decimal(elapsed) / span
                offset = (right.value - left.value) * distance
                amount = left.value + int(
                    offset.to_integral_value(rounding=ROUND_HALF_UP)
                )
                samples.append(
                    CapitalPoint(
                        date=left.date + DAY * elapsed, value=amount, interpolated=True
                    )
                )
            samples.append(right)
        points = samples
    change = points[-1].value - points[0].value
    return CapitalSeries(
        period=period,
        start=start,
        end=end,
        change=change,
        change_percent=percentage(change, points[0].value),
        points=points,
    )


def shares(values: dict[str, int], labels: dict[str, str]) -> list[Share]:
    total = sum(values.values())
    return [
        Share(
            key=key,
            label=label,
            amount=values[key],
            percent=percentage(values[key], total),
        )
        for key, label in labels.items()
    ]


def cash_month(row: list) -> CashMonth:
    month, active, expenses, *passive = row
    return CashMonth(
        date=date.fromisoformat(month),
        income=active + sum(passive),
        expenses=expenses,
        passive_income=sum(passive),
    )


@lru_cache(maxsize=6)
def get_dashboard(period: Period) -> Dashboard:
    data = fixture()
    as_of = date.fromisoformat(data["as_of"])
    categories: dict[str, int] = defaultdict(int)
    currencies: dict[str, int] = defaultdict(int)
    liquid = 0
    for asset in data["assets"]:
        amount = asset["usd_minor"]
        categories[asset["category"]] += amount
        currencies[asset["currency"]] += amount
        if asset.get("liquid"):
            liquid += amount

    assets = sum(categories.values())
    liabilities = data["liabilities"]
    previous_assets = data["previous_assets"]
    previous_liabilities = data["previous_liabilities"]
    net = assets - liabilities
    previous_net = previous_assets - previous_liabilities
    cash = [cash_month(row) for row in data["cash_flow"]]
    current, previous = cash[-1], cash[-2]
    saving = percent_ratio(current.income - current.expenses, current.income)
    previous_saving = percent_ratio(
        previous.income - previous.expenses, previous.income
    )
    anchors = [
        CapitalPoint(date=date.fromisoformat(day), value=amount)
        for day, amount in data["capital_history"]
    ] + [
        CapitalPoint(date=month_end_before(as_of, 1), value=previous_net),
        CapitalPoint(date=as_of, value=net),
    ]
    metrics = [
        money_metric("net_worth", net, previous_net),
        money_metric("assets", assets, previous_assets),
        money_metric("liabilities", liabilities, previous_liabilities),
        money_metric("liquid", liquid, data["previous_liquid"]),
        money_metric("income", current.income, previous.income),
        money_metric("expenses", current.expenses, previous.expenses),
        money_metric("passive", current.passive_income, previous.passive_income),
        Metric(
            key="savings",
            value=round_percent(saving),
            change=round_percent(saving - previous_saving),
            unit="percent",
            change_unit="percentage_points",
        ),
    ]
    return Dashboard(
        as_of=as_of,
        metrics=metrics,
        capital=capital_series(period, anchors),
        asset_categories=shares(categories, ASSET_CATEGORIES),
        asset_currencies=shares(currencies, CURRENCIES),
        cash_flow=cash,
        passive_sources=shares(
            dict(zip(PASSIVE_SOURCES, data["cash_flow"][-1][3:], strict=True)),
            PASSIVE_SOURCES,
        ),
        goals=[
            Goal(**goal, progress=percentage(goal["saved"], goal["target"]))
            for goal in data["goals"]
        ],
        risks=[
            Risk(
                key="concentration",
                label="Концентрация активов",
                description="В демопортфеле недвижимость занимает крупнейшую долю.",
            ),
            Risk(
                key="fx",
                label="Валютная структура",
                description="Активы учтены в шести валютах. Курсы и валютные сценарии появятся в будущем.",
            ),
            Risk(
                key="liquidity",
                label="Ликвидность",
                description="К ликвидному капиталу в этом примере отнесены деньги и депозиты.",
            ),
        ],
    )
