from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from backend.api.analytics_schemas import Basis, Period, Window
from backend.api.ledger_schemas import (
    AccountId,
    CalendarDate,
    CategoryCode,
    Command,
    CurrencyCode,
    HistoryKind,
)
from backend.services.money import DECIMAL_PATTERN

DecimalInput = Annotated[
    str, StringConstraints(strict=True, max_length=58, pattern=f"^{DECIMAL_PATTERN}$")
]
Provider = Literal["cbu", "cbr"]
Mode = Literal["strict", "estimated"]
Timestamp = Annotated[str, StringConstraints(max_length=40)]


class PolicyInput(Command):
    base_currency: CurrencyCode
    max_age_days: Annotated[int, Field(strict=True, ge=0, le=90)] = 7
    provider: Provider = "cbu"
    allow_downloads: bool = False


class Policy(PolicyInput):
    id: int
    recorded_at: str


class QuoteInput(Command):
    from_currency: CurrencyCode
    to_currency: CurrencyCode
    rate_date: CalendarDate
    rate: DecimalInput
    source_unit: DecimalInput = "1"
    source_label: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    manual_reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)
    ]
    supersedes_id: Annotated[int, Field(gt=0)] | None = None


class Quote(BaseModel):
    id: int
    source_id: str
    dataset_key: str
    from_currency: CurrencyCode
    to_currency: CurrencyCode
    rate_date: CalendarDate
    rate: str
    source_rate: str
    source_unit: str
    quote_type: Literal["reference", "manual"]
    quality: Literal["user_provided", "source_validated"]
    source_label: str
    source_timezone: str | None
    retrieved_at: str
    published_at: str | None
    recorded_at: str
    manual_reason: str | None
    supersedes_id: int | None
    payload_hash: str


class QuoteQuery(Command):
    from_currency: CurrencyCode | None = None
    to_currency: CurrencyCode | None = None
    on: CalendarDate | None = None
    limit: Annotated[int, Field(ge=1, le=250)] = 100


class RateQuery(Command):
    from_currency: CurrencyCode
    to_currency: CurrencyCode
    on: CalendarDate
    mode: Mode = "estimated"
    known_at: Timestamp | None = None


class ValuationQuery(Command):
    base_currency: CurrencyCode | None = None
    period: Period = "all"
    start: CalendarDate | None = None
    end: CalendarDate | None = None
    basis: Basis = "cash_received"
    mode: Mode = "estimated"
    account: AccountId | None = None
    source_currency: CurrencyCode | None = None
    category: CategoryCode | None = None
    category_scope: Literal["subtree", "direct"] = "subtree"
    kind: HistoryKind | None = None
    include_inputs: bool = False
    known_at: Timestamp | None = None


class QuoteDownload(Command):
    provider: Provider | None = None
    on: CalendarDate
    refresh: bool = False


class ResolvedRate(BaseModel):
    rate: str | None
    status: Literal["identity", "ok", "stale", "missing"]
    age_days: int | None
    kind: Literal["identity", "direct", "inverse", "cross"] | None
    origin: Literal["manual", "primary", "reserve"] | None
    quotes: list[dict]


class FxMetric(BaseModel):
    value: str | None
    known_subtotal: str | None
    status: str
    reason: list[str]


class ValuationResponse(BaseModel):
    currency: CurrencyCode
    exponent: int
    window: Window
    known_at: str
    recalculated: bool
    method: str
    policy_id: int
    basis: Basis
    mode: Mode
    flow_filters: dict[str, str | None]
    opening: dict[str, FxMetric]
    capital: dict[str, FxMetric]
    flows: dict[str, FxMetric]
    accounts: list[dict]
    structure: list[dict]
    coverage: dict[str, int]
    history: list[dict]
    bridge: dict
    missing_pairs: list[dict]
    quote_ids: list[int]
    stale_quotes: list[dict]
    event_ids: list[int] | None = None


class DownloadResult(BaseModel):
    source_id: Provider
    requested_date: CalendarDate
    cached: bool
    saved: int
