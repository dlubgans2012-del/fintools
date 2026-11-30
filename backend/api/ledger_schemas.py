import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from backend.services.money import MINOR_PATTERN

MinorText = Annotated[str, StringConstraints(strict=True, pattern=f"^{MINOR_PATTERN}$")]
TotalText = str  # Aggregated balances can exceed int64.
AccountKind = Literal["bank", "cash", "liability"]
CurrencyCode = Literal["USD", "EUR", "RUB", "UZS", "THB", "VND"]
EventKind = Literal[
    "opening",
    "salary",
    "other_income",
    "expense",
    "transfer",
    "loan_draw",
    "loan_payment",
    "interest_payment",
    "interest_accrual",
    "refund",
]
HistoryKind = EventKind | Literal["reversal"]
EventStatus = Literal["draft", "posted"]
ExpenseCategory = Literal["food", "housing", "transport", "health", "other_expense"]
AccountName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
AccountId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


def require_calendar_date(value):
    if type(value) is date or (
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
    ):
        return value
    raise ValueError("Expected a calendar date in YYYY-MM-DD format")


CalendarDate = Annotated[date, BeforeValidator(require_calendar_date)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateAccount(Command):
    name: AccountName
    kind: AccountKind
    currency_code: CurrencyCode = "USD"


class EventInput(Command):
    type: EventKind
    effective_date: CalendarDate
    amount_minor: MinorText
    account_id: AccountId
    related_account_id: AccountId | None = None
    category_code: ExpenseCategory | None = None
    fee_minor: MinorText | None = None
    interest_minor: MinorText | None = None
    from_accrual: bool | None = None
    tax_minor: MinorText | None = None
    refund_of: Annotated[int, Field(gt=0, strict=True)] | None = None
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)] | None
    ) = None


class Currency(BaseModel):
    code: CurrencyCode
    name: str
    exponent: int


class Category(BaseModel):
    code: ExpenseCategory
    name: str


class ReferenceData(BaseModel):
    data_mode: Literal["synthetic"] = "synthetic"
    base_currency: Literal["USD"] = "USD"
    currencies: list[Currency]
    expense_categories: list[Category]


class Account(BaseModel):
    id: str
    name: str
    kind: AccountKind
    currency_code: CurrencyCode
    archived_at: str | None
    balance_minor: TotalText


class CurrencyBalance(BaseModel):
    currency_code: CurrencyCode
    assets_minor: TotalText
    liabilities_minor: TotalText
    net_worth_minor: TotalText


class AccountSnapshot(BaseModel):
    as_of: date
    accounts: list[Account]
    balances: list[CurrencyBalance]


class EventSummary(BaseModel):
    id: int
    type: HistoryKind
    status: EventStatus
    effective_date: date
    description: str | None
    reversal_of: int | None
    replacement_of: int | None
    refund_of: int | None
    account_name: str | None
    related_account_name: str | None
    currency_code: CurrencyCode | None
    amount_minor: MinorText | None
    reversed_by: int | None
    replaced_by: int | None


class JournalLine(BaseModel):
    line_no: int
    account_id: str
    account_name: str
    currency_code: CurrencyCode
    amount_minor: MinorText
    role: str
    category_code: str | None


class EventDetail(EventSummary):
    command: EventInput | None
    recorded_at: str
    posted_at: str | None
    lines: list[JournalLine]


class Correction(BaseModel):
    reversal: EventDetail
    replacement: EventDetail
