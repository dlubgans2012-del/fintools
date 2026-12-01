"""Monthly spending plans and actuals from the cash expense view."""

from datetime import date

from sqlalchemy import delete, func, insert, select

from backend.api.analytics_schemas import Filters, Window
from backend.services import ledger
from backend.services.analytics import (
    calendar_month,
    fraction,
    month_end,
    monthly_report,
)
from backend.services.category_catalog import ancestors, read_categories
from backend.services.money import parse_minor
from backend.storage.analytics import budgets
from backend.storage.database import immediate_transaction


def first_day(month):
    try:
        return date.fromisoformat(f"{month}-01")
    except ValueError:
        raise ledger.LedgerError("invalid_budget_month") from None


def stored(connection, month, currency):
    return dict(
        connection.execute(
            select(budgets.c.scope, budgets.c.amount_minor).where(
                budgets.c.month == month,
                budgets.c.currency_code == currency,
            )
        ).all()
    )


def budget_line(code, name, plan, actual, category=None):
    delta = actual - plan if plan is not None else None
    return {
        "category_code": code,
        "name": name,
        "archived": bool(category and category.archived_at),
        "parent_code": category.parent_code if category else None,
        "planned_minor": str(plan) if plan is not None else None,
        "actual_minor": str(actual),
        "variance_minor": str(delta) if delta is not None else None,
        "remaining_minor": str(max(-delta, 0)) if delta is not None else None,
        "excess_minor": str(max(delta, 0)) if delta is not None else None,
        "utilization": fraction(actual, plan) if plan is not None else None,
    }


def budget_report(connection, month, currency, today):
    start = first_day(month)
    catalog = read_categories(connection)
    plans = stored(connection, month, currency)
    selected = {code: amount for code, amount in plans.items() if code}
    actuals = {}
    if start <= today:
        window = Window(start=start, end=min(month_end(start), today))
        actuals = monthly_report(
            connection,
            Filters(currency=currency, basis="cash_received"),
            window,
            catalog,
        )[0].expense

    allocated = dict.fromkeys(selected, 0)
    unplanned = {}
    for code, value in actuals.items():
        owner = next(
            (parent for parent in ancestors(catalog, code) if parent in selected), None
        )
        if owner is None:
            if value:
                unplanned[code] = value
        else:
            allocated[owner] += value

    lines = [
        budget_line(code, catalog[code].name, selected.get(code), value, catalog[code])
        for code, value in (allocated | unplanned).items()
    ]
    total = plans.get("")
    category_total = sum(selected.values())
    return {
        "month": month,
        "currency": currency,
        "as_of": today,
        "total": budget_line(None, "Общий бюджет", total, sum(actuals.values())),
        "lines": sorted(
            lines, key=lambda line: (line["planned_minor"] is None, line["name"])
        ),
        "category_total_minor": str(category_total),
        "unplanned_minor": str(sum(unplanned.values())),
        "overallocated_minor": str(max(0, category_total - total))
        if total is not None
        else "0",
        "has_plan": bool(plans),
    }


def read_budget(engine, month, currency):
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        return budget_report(connection, month, currency, date.today())


def check_editable(month, today):
    if first_day(month) < calendar_month(today):
        raise ledger.LedgerError("budget_history_read_only", 409)


def save_budget(engine, month, currency, payload):
    today = date.today()
    check_editable(month, today)
    with immediate_transaction(engine) as connection:
        catalog = read_categories(connection)
        lines = {
            line.category_code: parse_minor(line.amount_minor) for line in payload.lines
        }
        if len(lines) != len(payload.lines):
            raise ledger.LedgerError("duplicate_budget_category")
        for code in lines:
            if code not in catalog or catalog[code].kind != "expense":
                raise ledger.LedgerError("invalid_budget_category")
            if any(
                parent in lines
                for parent in ancestors(catalog, catalog[code].parent_code)
            ):
                raise ledger.LedgerError("overlapping_budget_categories")
        if payload.total_minor is not None:
            lines[""] = parse_minor(payload.total_minor)
        if any(amount < 0 for amount in lines.values()):
            raise ledger.LedgerError("negative_budget")
        connection.execute(
            delete(budgets).where(
                budgets.c.month == month, budgets.c.currency_code == currency
            )
        )
        insert_plan(connection, month, currency, lines)
        return budget_report(connection, month, currency, today)


def insert_plan(connection, month, currency, lines):
    if lines:
        connection.execute(
            insert(budgets),
            [
                {
                    "month": month,
                    "currency_code": currency,
                    "scope": code,
                    "category_code": code or None,
                    "amount_minor": amount,
                }
                for code, amount in lines.items()
            ],
        )


def copy_budget(engine, month, currency):
    today = date.today()
    check_editable(month, today)
    previous = calendar_month(first_day(month), -1).isoformat()[:7]
    with immediate_transaction(engine) as connection:
        if stored(connection, month, currency):
            raise ledger.LedgerError("budget_already_exists", 409)
        source = stored(connection, previous, currency)
        if not source:
            raise ledger.LedgerError("previous_budget_missing", 404)
        insert_plan(connection, month, currency, source)
        return budget_report(connection, month, currency, today)


def history(engine):
    with engine.connect() as connection:
        return (
            connection.execute(
                select(
                    budgets.c.month,
                    budgets.c.currency_code.label("currency"),
                    func.max(budgets.c.amount_minor)
                    .filter(budgets.c.scope == "")
                    .label("total_minor"),
                    func.count(budgets.c.category_code).label("category_count"),
                )
                .group_by(budgets.c.month, budgets.c.currency_code)
                .order_by(budgets.c.month.desc(), budgets.c.currency_code)
            )
            .mappings()
            .all()
        )
