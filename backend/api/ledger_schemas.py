import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from backend.services.money import DECIMAL_PATTERN, MAX_MINOR, MINOR_PATTERN

MinorText = Annotated[str, StringConstraints(strict=True, pattern=f"^{MINOR_PATTERN}$")]
TotalText = str  # Aggregated balances can exceed int64.
SalaryBasis = Literal["gross", "net_only"]
OpeningStatus = Literal["unknown", "confirmed_zero", "posted"]
AccountKind = Literal["bank", "cash", "liability"]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
EventKind = Literal[
    "opening",
    "salary",
    "other_income",
    "expense",
    "transfer",
    "exchange",
    "loan_draw",
    "loan_payment",
    "interest_payment",
    "interest_accrual",
    "refund",
]
HistoryKind = EventKind | Literal["reversal"]
EventStatus = Literal["draft", "posted"]
CategoryCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
IncomeSource = Literal["active", "passive", "other", "unclassified"]
Recurrence = Literal["recurring", "nonrecurring"]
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


class OpeningZeroInput(Command):
    effective_date: CalendarDate


class EventInput(Command):
    type: EventKind
    effective_date: CalendarDate
    amount_minor: MinorText
    account_id: AccountId
    related_account_id: AccountId | None = None
    category_code: CategoryCode | None = None
    fee_minor: MinorText | None = None
    received_minor: MinorText | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    exchange_rate: (
        Annotated[
            str,
            StringConstraints(
                strict=True, max_length=58, pattern=f"^{DECIMAL_PATTERN}$"
            ),
        ]
        | None
    ) = Field(default=None, exclude_if=lambda value: value is None)
    fee_account_id: AccountId | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    interest_minor: MinorText | None = None
    from_accrual: bool | None = None
    tax_minor: MinorText | None = None
    salary_basis: SalaryBasis | None = None
    recurrence: Recurrence | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    refund_of: Annotated[int, Field(gt=0, le=MAX_MINOR, strict=True)] | None = None
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)] | None
    ) = None


CorrectionReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)
]


class ReversalInput(Command):
    correction_reason: CorrectionReason


class CorrectionInput(EventInput):
    correction_reason: CorrectionReason
    confirm_account_change: bool = False


class Currency(BaseModel):
    code: CurrencyCode
    name: str
    exponent: int
    symbol: str
    active: bool


class Category(BaseModel):
    code: CategoryCode
    name: str
    parent_code: CategoryCode | None = None
    archived_at: str | None = None
    income_source: IncomeSource | None = None


class ReferenceData(BaseModel):
    data_mode: Literal["synthetic"] = "synthetic"
    base_currency: CurrencyCode = "USD"
    currencies: list[Currency]
    expense_categories: list[Category]
    income_categories: list[Category]


class Account(BaseModel):
    id: str
    name: str
    kind: AccountKind
    currency_code: CurrencyCode
    archived_at: str | None
    balance_minor: TotalText
    opening_status: OpeningStatus
    opening_date: date | None


class CurrencyBalance(BaseModel):
    currency_code: CurrencyCode
    assets_minor: TotalText
    liabilities_minor: TotalText
    net_worth_minor: TotalText
    opening_balances_complete: bool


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
    correction_reason: str | None
    salary_basis: SalaryBasis | None
    reversal_of: int | None
    replacement_of: int | None
    refund_of: int | None
    account_name: str | None
    related_account_name: str | None
    currency_code: CurrencyCode | None
    amount_minor: MinorText | None
    received_minor: MinorText | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    received_currency: CurrencyCode | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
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


class ExchangeBalance(BaseModel):
    account_id: AccountId
    name: str
    currency_code: CurrencyCode
    before_minor: TotalText
    change_minor: TotalText
    after_minor: TotalText


class ExchangePreview(BaseModel):
    effective_date: date
    from_currency: CurrencyCode
    to_currency: CurrencyCode
    actual_rate: str
    effective_rate: str | None
    fee_status: Literal["explicit", "none", "unknown"]
    fee_currency: CurrencyCode | None
    balances: list[ExchangeBalance]


class EventDetail(EventSummary):
    command: EventInput | None
    recorded_at: str
    posted_at: str | None
    lines: list[JournalLine]
    actual_exchange_rate: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class Correction(BaseModel):
    reversal: EventDetail
    replacement: EventDetail
