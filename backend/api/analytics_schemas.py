from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from backend.api.ledger_schemas import (
    AccountId,
    AccountName,
    CalendarDate,
    Category,
    CategoryCode,
    Command,
    CurrencyCode,
    HistoryKind,
    IncomeSource,
    MinorText,
)

CategoryKind = Literal["income", "expense"]
Period = Literal["month", "previous_month", "quarter", "year", "custom", "all"]
Basis = Literal["accrual", "cash_received"]
Measure = Literal[
    "income",
    "expense",
    "passive",
    "cash_flow",
    "asset",
    "net_worth",
    "liability",
    "principal_paid",
    "interest_paid",
    "fees",
]
Month = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]


class CategoryItem(Category):
    kind: CategoryKind
    income_source: IncomeSource | None


class NewCategory(Command):
    name: AccountName
    kind: CategoryKind
    parent_code: CategoryCode | None = None
    income_source: IncomeSource | None = None


class RenameCategory(Command):
    name: AccountName


class Filters(Command):
    period: Period = "month"
    start: CalendarDate | None = None
    end: CalendarDate | None = None
    currency: CurrencyCode = "USD"
    account: AccountId | None = None
    category: CategoryCode | None = None
    category_scope: Literal["subtree", "direct"] = "subtree"
    kind: HistoryKind | None = None
    basis: Basis = "accrual"


class DetailFilters(Filters):
    limit: int = Field(default=30, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=30)


class Window(BaseModel):
    start: date
    end: date


class Metric(BaseModel):
    value: str | None
    status: Literal[
        "ok", "empty", "incomplete", "unavailable", "undefined", "provisional"
    ] = "ok"
    reason: str | None = None
    known_subtotal: str | None = None


class Breakdown(BaseModel):
    code: str
    name: str
    parent_code: str | None = None
    archived: bool = False
    amount_minor: str
    share: str | None = None


class TrendPoint(Window):
    values: dict[str, Metric]


class BalanceItem(BaseModel):
    id: str
    name: str
    kind: str
    archived: bool
    opening_status: str
    balance_minor: str


class AnalyticsReport(BaseModel):
    methodology: Literal["CA-FM-1.1"] = "CA-FM-1.1"
    data_mode: Literal["synthetic"] = "synthetic"
    filters: Filters
    window: Window
    previous_window: Window | None
    currencies: list[str]
    has_accounts: bool
    has_events: bool
    mixed_currencies: bool
    opening: dict[str, Metric]
    metrics: dict[str, Metric]
    previous: dict[str, Metric] | None
    change: dict[str, Metric] | None
    accounts: list[BalanceItem]
    opening_accounts: list[BalanceItem]
    monthly: list[TrendPoint]
    income_structure: list[Breakdown]
    expense_structure: list[Breakdown]
    passive_sources: list[Breakdown]
    asset_structure: list[Breakdown]


class DetailRow(BaseModel):
    id: int
    date: date
    type: HistoryKind
    description: str | None
    reversal_of: int | None
    replacement_of: int | None
    contribution_minor: str


class DetailPage(BaseModel):
    window: Window
    currency: CurrencyCode
    items: list[DetailRow]
    next_cursor: str | None


class BudgetLineInput(Command):
    category_code: CategoryCode
    amount_minor: MinorText


class BudgetInput(Command):
    total_minor: MinorText | None = None
    lines: list[BudgetLineInput] = Field(default_factory=list, max_length=1000)


class BudgetLine(BaseModel):
    category_code: str | None
    name: str
    archived: bool = False
    parent_code: str | None = None
    planned_minor: str | None
    actual_minor: str
    variance_minor: str | None
    remaining_minor: str | None
    excess_minor: str | None
    utilization: str | None


class BudgetReport(BaseModel):
    month: Month
    currency: CurrencyCode
    basis: Literal["cash_received"] = "cash_received"
    total: BudgetLine
    lines: list[BudgetLine]
    category_total_minor: str
    unplanned_minor: str
    overallocated_minor: str
    has_plan: bool
    as_of: date


class BudgetHistory(BaseModel):
    month: Month
    currency: CurrencyCode
    total_minor: str | None
    category_count: int
