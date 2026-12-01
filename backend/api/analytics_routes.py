from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from backend.api.analytics_schemas import (
    AnalyticsReport,
    BudgetHistory,
    BudgetInput,
    BudgetReport,
    CategoryItem,
    DetailFilters,
    DetailPage,
    Filters,
    Measure,
    Month,
    NewCategory,
    RenameCategory,
)
from backend.api.ledger_routes import LocalEngine, Synthetic
from backend.api.ledger_schemas import CategoryCode, CurrencyCode, require_calendar_date
from backend.services import analytics, budget, category_catalog
from backend.services.ledger import LedgerError
from backend.services.money import MAX_MINOR

router = APIRouter(prefix="/analytics", tags=["analytics"])
ReportQuery = Annotated[Filters, Query()]


@router.get("/dashboard", response_model=AnalyticsReport)
@router.get("/cash-flow", response_model=AnalyticsReport)
@router.get("/passive-income", response_model=AnalyticsReport)
def report(engine: LocalEngine, filters: ReportQuery):
    """Compute an exact, single-currency, calendar-period report from posted entries."""
    return analytics.report(engine, filters)


@router.get("/details/{measure}", response_model=DetailPage)
def details(
    engine: LocalEngine,
    filters: Annotated[DetailFilters, Query()],
    measure: Measure,
):
    """Read signed journal contributions with stable date and event-ID pagination."""
    cursor = filters.cursor
    after = None
    if cursor:
        try:
            raw_date, raw_id = cursor.split(":")
            event_id = int(raw_id)
            if not 0 < event_id <= MAX_MINOR:
                raise ValueError
            after = date.fromisoformat(require_calendar_date(raw_date)), event_id
        except ValueError:
            raise LedgerError("invalid_report_cursor") from None
    return analytics.detail(engine, filters, measure, filters.limit, after)


@router.get("/categories", response_model=list[CategoryItem])
def categories(engine: LocalEngine):
    with engine.connect() as connection:
        return list(category_catalog.read_categories(connection).values())


@router.post(
    "/categories",
    response_model=CategoryItem,
    status_code=201,
    dependencies=[Synthetic],
)
def create_category(engine: LocalEngine, payload: NewCategory):
    return category_catalog.create_category(engine, payload)


@router.patch(
    "/categories/{code}", response_model=CategoryItem, dependencies=[Synthetic]
)
def rename_category(engine: LocalEngine, code: CategoryCode, payload: RenameCategory):
    return category_catalog.change_category(engine, code, name=payload.name)


@router.put(
    "/categories/{code}/archive", response_model=CategoryItem, dependencies=[Synthetic]
)
def archive_category(engine: LocalEngine, code: CategoryCode):
    return category_catalog.change_category(engine, code)


@router.get("/budgets", response_model=list[BudgetHistory])
def budget_history(engine: LocalEngine):
    return [
        {
            **row,
            "total_minor": str(row.total_minor)
            if row.total_minor is not None
            else None,
        }
        for row in budget.history(engine)
    ]


@router.get("/budgets/{month}/{currency}", response_model=BudgetReport)
def read_budget(engine: LocalEngine, month: Month, currency: CurrencyCode):
    return budget.read_budget(engine, month, currency)


@router.put(
    "/budgets/{month}/{currency}", response_model=BudgetReport, dependencies=[Synthetic]
)
def save_budget(
    engine: LocalEngine, month: Month, currency: CurrencyCode, payload: BudgetInput
):
    return budget.save_budget(engine, month, currency, payload)


@router.post(
    "/budgets/{month}/{currency}/copy-previous",
    response_model=BudgetReport,
    dependencies=[Synthetic],
)
def copy_budget(engine: LocalEngine, month: Month, currency: CurrencyCode):
    return budget.copy_budget(engine, month, currency)
