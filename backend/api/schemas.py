from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

Period = Literal["1m", "3m", "6m", "1y", "3y", "all"]
Theme = Literal["dark", "light"]
AllocationView = Literal["categories", "currencies"]
PassiveView = Literal["trend", "sources"]
CashFlowView = Literal["chart", "table"]


class Preferences(BaseModel):
    theme: Theme = "dark"
    sidebar_collapsed: bool = False
    capital_period: Period = "1y"
    allocation_view: AllocationView = "categories"
    passive_view: PassiveView = "trend"
    cash_flow_view: CashFlowView = "chart"
    base_currency: Literal["USD"] = "USD"


class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, json_schema_extra={"minProperties": 1}
    )
    theme: Theme | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    sidebar_collapsed: bool | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    capital_period: Period | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    allocation_view: AllocationView | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )
    passive_view: PassiveView | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )
    cash_flow_view: CashFlowView | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )

    @model_validator(mode="after")
    def require_values(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Provide at least one setting and no null values")
        return self


class Metric(BaseModel):
    key: str
    value: int | Decimal
    change: Decimal
    unit: Literal["usd_minor", "percent"]
    change_unit: Literal["percent", "percentage_points"]


class CapitalPoint(BaseModel):
    date: date
    value: int
    interpolated: bool = False


class CapitalSeries(BaseModel):
    period: Period
    start: date
    end: date
    change: int
    change_percent: Decimal
    points: list[CapitalPoint]


class Share(BaseModel):
    key: str
    label: str
    amount: int
    percent: Decimal


class CashMonth(BaseModel):
    date: date
    income: int
    expenses: int
    passive_income: int


class Goal(BaseModel):
    key: str
    name: str
    saved: int
    target: int
    date: date
    progress: Decimal


class Risk(BaseModel):
    key: str
    label: str
    description: str


class Dashboard(BaseModel):
    as_of: date
    currency: Literal["USD"] = "USD"
    metrics: list[Metric]
    capital: CapitalSeries
    asset_categories: list[Share]
    asset_currencies: list[Share]
    cash_flow: list[CashMonth]
    passive_sources: list[Share]
    goals: list[Goal]
    risks: list[Risk]
