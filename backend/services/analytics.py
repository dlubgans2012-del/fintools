"""Exact CA-FM-1.1 reporting directly from the posted journal."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.engine import Engine

from backend.api.analytics_schemas import Filters, Metric, Window
from backend.services import ledger
from backend.services.category_catalog import ancestors, read_categories
from backend.storage.ledger import accounts, events, journal_lines

DAY = timedelta(days=1)
MIN_DATE = date(1, 1, 1)
MAX_DATE = date(9999, 12, 31)

INCOME = "operating_income"
CASH_ROLES = (
    "operating_income",
    "operating_expense",
    "refund",
    "fee",
    "interest_payment",
)
EXPENSE_ROLES = (
    "operating_expense",
    "refund",
    "fee",
    "tax",
    "interest_accrual",
    "interest_payment",
)
FINANCING = ("debt_draw", "principal_repayment")


def calendar_month(day: date, shift: int = 0) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + shift, 12)
    if not 1 <= year <= 9999:
        raise ledger.LedgerError("period_out_of_range")
    return date(year, month + 1, 1)


def month_end(day: date) -> date:
    return (
        MAX_DATE
        if (day.year, day.month) == (9999, 12)
        else calendar_month(day, 1) - DAY
    )


def fraction(numerator: int, denominator: int) -> str | None:
    if denominator <= 0:
        return None
    with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
        return format(
            (Decimal(numerator) / denominator).quantize(Decimal("0.000000000001")), "f"
        )


def metric(value=None, status="ok", reason=None, known=None):
    return Metric(
        value=str(value) if value is not None else None,
        status=status,
        reason=reason,
        known_subtotal=str(known) if known is not None else None,
    )


def ratio(numerator, denominator):
    value = fraction(numerator, denominator)
    return (
        metric(value)
        if value is not None
        else metric(status="undefined", reason="nonpositive_denominator")
    )


def windows(connection, filters: Filters, today: date) -> tuple[Window, Window | None]:
    period = filters.period
    if period != "custom" and (filters.start is not None or filters.end is not None):
        raise ledger.LedgerError("custom_period_required")
    if period == "custom":
        if (
            not filters.start
            or not filters.end
            or filters.start > filters.end
            or filters.end > today
        ):
            raise ledger.LedgerError("invalid_report_period")
        start, end, months = filters.start, filters.end, 0
    elif period == "all":
        first = connection.scalar(
            select(func.min(events.c.effective_date)).where(events.c.status == "posted")
        )
        zero = connection.scalar(select(func.min(accounts.c.opening_zero_confirmed_on)))
        return Window(
            start=min(day for day in (first, zero, today) if day is not None), end=today
        ), None
    elif period == "previous_month":
        start = calendar_month(today, -1)
        end, months = month_end(start), 1
    elif period == "month":
        start, end, months = calendar_month(today), today, 1
    elif period == "quarter":
        start = date(today.year, ((today.month - 1) // 3) * 3 + 1, 1)
        end, months = today, 3
    else:
        start, end, months = date(today.year, 1, 1), today, 12

    previous = None
    if months and start.year * 12 + start.month - 1 - months >= 12:
        prior_start = calendar_month(start, -months)
        same_month = calendar_month(end, -months)
        prior_end = (
            month_end(same_month)
            if end == month_end(end)
            else same_month.replace(day=min(end.day, month_end(same_month).day))
        )
        previous = Window(start=prior_start, end=prior_end)
    elif not months and (start - MIN_DATE).days > (end - start).days:
        previous = Window(start=start - (end - start) - DAY, end=start - DAY)
    return Window(start=start, end=end), previous


def month_windows(window):
    start = window.start
    while True:
        end = min(window.end, month_end(start))
        yield Window(start=start, end=end)
        if end == window.end:
            break
        start = end + DAY


def fact_rows(filters, window, catalog, measure=None):
    """One row per economically relevant journal line, using original metadata for reversals."""
    original = events.alias("reversed_event")
    raw = func.coalesce(original.c.command, events.c.command)
    income_category = journal_lines.c.category_code
    category = case(
        (
            and_(
                accounts.c.kind.in_(ledger.ASSET_KINDS),
                journal_lines.c.role == "interest_payment",
            ),
            "interest",
        ),
        (
            journal_lines.c.role == INCOME,
            func.coalesce(
                income_category,
                func.json_extract(raw, "$.category_code"),
                case(
                    (
                        func.coalesce(original.c.type, events.c.type) == "salary",
                        "salary",
                    ),
                    else_="other",
                ),
            ),
        ),
        else_=income_category,
    )
    category_row = ledger.categories.alias("fact_category")
    role = journal_lines.c.role
    cash = accounts.c.kind.in_(ledger.ASSET_KINDS)
    categorized_expense = and_(income_category.is_not(None), role.in_(EXPENSE_ROLES))
    recognized_expense = (
        categorized_expense
        if filters.basis == "accrual"
        else or_(
            and_(
                categorized_expense,
                role.not_in(("interest_accrual", "interest_payment", "tax")),
            ),
            and_(cash, role == "interest_payment"),
        )
    )
    recognized_income = and_(income_category.is_not(None), role == INCOME)
    selected = [
        events.c.id,
        events.c.effective_date,
        events.c.type,
        events.c.description,
        events.c.reversal_of,
        events.c.replacement_of,
        role,
        journal_lines.c.amount_minor,
        cash.label("cash"),
        category.label("category"),
        recognized_expense.label("expense"),
        category_row.c.income_source,
        func.json_extract(raw, "$.salary_basis").label("income_basis"),
        func.json_extract(raw, "$.recurrence").label("recurrence"),
        func.json_extract(raw, "$.tax_minor").label("withheld_minor"),
    ]
    query = (
        select(*selected)
        .select_from(
            events.join(journal_lines, journal_lines.c.event_id == events.c.id)
            .join(accounts, accounts.c.id == journal_lines.c.account_id)
            .outerjoin(original, original.c.id == events.c.reversal_of)
            .outerjoin(category_row, category_row.c.code == category)
        )
        .where(
            events.c.status == "posted",
            events.c.effective_date.between(window.start, window.end),
            journal_lines.c.currency_code == filters.currency,
            or_(
                recognized_income,
                recognized_expense,
                and_(cash, role.in_((*CASH_ROLES, *FINANCING))),
            ),
        )
    )
    if filters.kind:
        query = query.where(
            func.coalesce(original.c.type, events.c.type) == filters.kind
            if filters.kind != "reversal"
            else events.c.type == "reversal"
        )
    if filters.account:
        match = journal_lines.alias("scope_line")
        interest_account = f"{filters.currency}:interest:{filters.account}"
        query = query.where(
            or_(
                exists(
                    select(match.c.event_id).where(
                        match.c.event_id == events.c.id,
                        match.c.account_id.in_((filters.account, interest_account)),
                    )
                ),
                func.json_extract(raw, "$.account_id") == filters.account,
                func.json_extract(raw, "$.related_account_id") == filters.account,
            )
        )
    if filters.category:
        codes = [
            code for code in catalog if filters.category in ancestors(catalog, code)
        ]
        # Select classified lines, including the corresponding cash effects for expenses/income.
        match = journal_lines.alias("category_line")
        query = query.where(
            or_(
                category.in_(codes),
                and_(
                    cash,
                    category.is_(None),
                    exists(
                        select(match.c.event_id).where(
                            match.c.event_id == events.c.id,
                            match.c.category_code.in_(codes),
                            match.c.role == role,
                        )
                    ),
                ),
            )
        )
    if measure == "income":
        query = query.where(recognized_income)
    elif measure == "passive":
        query = query.where(
            recognized_income, category_row.c.income_source == "passive"
        )
    elif measure == "expense":
        query = query.where(recognized_expense)
    elif measure == "cash_flow":
        query = query.where(cash)
    elif measure == "principal_paid":
        query = query.where(cash, role == "principal_repayment")
    elif measure == "interest_paid":
        query = query.where(cash, role == "interest_payment")
    elif measure == "fees":
        query = query.where(recognized_expense, role == "fee")
    return query


def contribution(row, basis):
    amount = row.amount_minor
    if row.role == INCOME and not row.cash:
        gross = -amount
        # A reversal uses the original command. Its sign is opposite to the original line.
        tax = int(row.withheld_minor or 0) * (1 if gross > 0 else -1)
        recorded = gross - tax if basis == "cash_received" else gross
        return recorded, gross - tax
    if row.expense:
        return (-amount if row.cash else amount), 0
    return amount, 0


class Flows:
    def __init__(self):
        self.values = defaultdict(int)
        self.income = defaultdict(int)
        self.expense = defaultdict(int)
        self.passive = defaultdict(int)
        self.source_unknown = defaultdict(int)

    def add(self, row, basis):
        value, disposable = contribution(row, basis)
        amounts = self.values
        if row.role == INCOME and not row.cash:
            self.income[row.category] += value
            amounts["income"] += value
            amounts["disposable_income"] += disposable
            if row.income_basis != "gross":
                self.source_unknown[row.income_source] += value
            if row.income_source == "passive":
                amounts["passive"] += value
                amounts["passive_received"] += disposable
                self.passive[row.category] += value
            amounts[f"{row.income_source or 'unclassified'}_income"] += value
            amounts[f"{row.recurrence or 'unknown_recurrence'}_income"] += value
        if row.expense:
            amounts["expense"] += value
            self.expense[row.category] += value
            if row.role == "fee":
                amounts["fees"] += value
        if row.cash:
            if row.role in CASH_ROLES:
                amounts["cfo"] += row.amount_minor
                if row.role != INCOME:
                    amounts["cash_consumption"] -= row.amount_minor
            if row.role in FINANCING:
                amounts["cff"] += row.amount_minor
            if row.role == "principal_repayment":
                amounts["principal_paid"] -= row.amount_minor
            if row.role == "interest_payment":
                amounts["interest_paid"] -= row.amount_minor

    def metrics(self, basis):
        amounts = self.values
        result = {
            name: metric(amounts[name])
            for name in (
                "income",
                "expense",
                "active_income",
                "passive",
                "passive_received",
                "other_income",
                "unclassified_income",
                "recurring_income",
                "nonrecurring_income",
                "unknown_recurrence_income",
                "disposable_income",
                "cash_consumption",
                "cfo",
                "cfi",
                "cff",
                "principal_paid",
                "interest_paid",
                "fees",
            )
        }
        if basis == "accrual":
            for name, sources in {
                "income": tuple(self.source_unknown),
                "active_income": ("active",),
                "passive": ("passive",),
                "other_income": ("other",),
                "unclassified_income": ("unclassified", None),
            }.items():
                if any(self.source_unknown[source] for source in sources):
                    result[name] = metric(
                        amounts[name], "provisional", "mixed_income_basis"
                    )
            for name in (
                "recurring_income",
                "nonrecurring_income",
                "unknown_recurrence_income",
            ):
                if any(self.source_unknown.values()) and amounts[name]:
                    result[name] = metric(
                        amounts[name], "provisional", "mixed_income_basis"
                    )
        result["cash_flow"] = metric(amounts["cfo"] + amounts["cfi"] + amounts["cff"])
        result["savings_amount"] = metric(
            amounts["disposable_income"] - amounts["cash_consumption"]
        )
        result["savings_rate"] = ratio(
            amounts["disposable_income"] - amounts["cash_consumption"],
            amounts["disposable_income"],
        )
        result["passive_share"] = ratio(amounts["passive"], amounts["income"])
        if (
            basis == "accrual"
            and any(self.source_unknown.values())
            and result["passive_share"].value is not None
        ):
            result["passive_share"] = metric(
                result["passive_share"].value, "provisional", "mixed_income_basis"
            )
        result["passive_coverage"] = ratio(
            amounts["passive_received"], amounts["cash_consumption"]
        )
        if result["passive_coverage"].value is not None:
            result["passive_coverage"] = metric(
                result["passive_coverage"].value,
                "provisional",
                "passive_costs_or_taxes_unknown",
            )
        for name, reason in {
            "free_cash_flow": "mandatory_principal_or_capex_unknown",
            "debt_to_income": "scheduled_payments_unknown",
            "net_income_debt_burden": "scheduled_payments_unknown",
            "passive_accrued": "passive_accrual_unavailable",
        }.items():
            result[name] = metric(status="unavailable", reason=reason)
        return result


def capital_entries(filters, end):
    return (
        select(
            events.c.effective_date,
            journal_lines.c.account_id,
            journal_lines.c.amount_minor,
            events.c.id,
            events.c.type,
            events.c.description,
            events.c.reversal_of,
            events.c.replacement_of,
        )
        .select_from(
            journal_lines.join(events).join(
                accounts, accounts.c.id == journal_lines.c.account_id
            )
        )
        .where(
            events.c.status == "posted",
            events.c.effective_date <= end,
            journal_lines.c.currency_code == filters.currency,
            accounts.c.kind.in_((*ledger.USER_KINDS, "interest_payable")),
        )
    )


class Capital:
    def __init__(self, connection, filters, start, end):
        rows = connection.execute(
            select(accounts)
            .where(
                accounts.c.currency_code == filters.currency,
                accounts.c.kind.in_((*ledger.USER_KINDS, "interest_payable")),
            )
            .order_by(accounts.c.name, accounts.c.id)
        ).mappings()
        self.accounts = {}
        self.account_ids = {}
        for row in rows:
            owner = (
                row.system_code.removeprefix("interest:")
                if row.kind == "interest_payable"
                else row.id
            )
            if filters.account is None or owner == filters.account:
                self.account_ids[row.id] = owner
                if row.kind != "interest_payable":
                    self.accounts[owner] = row
        self.openings = dict(connection.execute(ledger.active_openings()).all())
        self.initial = defaultdict(int)
        self.first_activity = {}
        self.changes = defaultdict(lambda: defaultdict(int))
        if self.account_ids:
            entries = capital_entries(filters, end).subquery()
            month = func.substr(entries.c.effective_date, 1, 7)
            bucket = case((entries.c.effective_date < start, ""), else_=month)
            for account, period, earliest, total in connection.execute(
                select(
                    entries.c.account_id,
                    bucket,
                    func.min(entries.c.effective_date),
                    func.exact_sum(entries.c.amount_minor),
                )
                .where(entries.c.account_id.in_(self.account_ids))
                .group_by(entries.c.account_id, bucket)
            ):
                owner = self.account_ids[account]
                seen = self.first_activity.setdefault(owner, earliest)
                self.first_activity[owner] = min(seen, earliest)
                if period:
                    self.changes[period][owner] += int(total)
                else:
                    self.initial[owner] += int(total)

    def snapshot(self, balances, as_of):
        amounts = {"assets": 0, "liabilities": 0, "net_worth": 0}
        asset_structure = defaultdict(int)
        visible = []
        missing_assets = missing_debt = False
        for key, row in self.accounts.items():
            created = date.fromisoformat(row.created_at[:10])
            first = self.first_activity.get(key, created)
            first = min(first, created, row.opening_zero_confirmed_on or created)
            if first > as_of:
                continue
            value = balances[key]
            debt = row.kind == "liability"
            opening, _ = ledger.confirmed_initial(row, self.openings.get(key), as_of)
            if opening == "unknown":
                missing_debt = True
                missing_assets |= not debt
            if value > 0:
                amounts["assets"] += value
                asset_structure[row.kind] += value
            else:
                amounts["liabilities"] -= value
            amounts["net_worth"] += value
            visible.append(
                {
                    "id": key,
                    "name": row.name,
                    "kind": row.kind,
                    "archived": row.archived_at is not None,
                    "opening_status": opening,
                    "balance_minor": str(-value if debt else value),
                }
            )
        if not visible:
            status = {
                key: metric(status="empty", reason="no_accounts_at_date")
                for key in amounts
            }
        else:
            status = {
                key: metric(
                    status="incomplete", reason="opening_balances_unknown", known=value
                )
                if (missing_assets if key == "assets" else missing_debt)
                else metric(value)
                for key, value in amounts.items()
            }
        status["liquid_net_worth"] = metric(
            status="unavailable", reason="liquid_availability_unknown"
        )
        status["liquid_asset_ratio"] = metric(
            status="unavailable", reason="liquid_availability_unknown"
        )
        return status, visible, asset_structure


def monthly_report(connection, filters, window, catalog):
    totals, monthly = Flows(), defaultdict(Flows)
    for row in connection.execute(fact_rows(filters, window, catalog)):
        totals.add(row, filters.basis)
        monthly[row.effective_date.isoformat()[:7]].add(row, filters.basis)
    return totals, monthly


def breakdown(values, catalog, total):
    return [
        {
            "code": code or "unclassified",
            "name": item.name if item else "Без категории",
            "parent_code": item.parent_code if item else None,
            "archived": bool(item and item.archived_at),
            "amount_minor": str(value),
            "share": fraction(value, total),
        }
        for code, value in sorted(
            values.items(), key=lambda entry: (-entry[1], entry[0] or "")
        )
        if value
        for item in (catalog.get(code),)
    ]


def difference(current, earlier):
    if current.value is None or earlier.value is None:
        return metric(status="unavailable", reason="comparison_data_missing")
    value = int(current.value) - int(earlier.value)
    if current.status == "provisional" or earlier.status == "provisional":
        return metric(value, "provisional", "mixed_income_basis")
    return metric(value)


def validate_scope(connection, filters, catalog):
    if filters.account:
        account = ledger.user_account(connection, filters.account)
        if account.currency_code != filters.currency:
            raise ledger.LedgerError("currency_mismatch")
    if filters.category and filters.category not in catalog:
        raise ledger.LedgerError("category_not_found", 404)


def report(engine: Engine, filters: Filters):
    today = date.today()
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        catalog = read_categories(connection)
        validate_scope(connection, filters, catalog)
        window, previous = windows(connection, filters, today)
        codes = list(
            connection.scalars(
                select(accounts.c.currency_code)
                .where(accounts.c.kind.in_(ledger.USER_KINDS))
                .distinct()
                .order_by(accounts.c.currency_code)
            )
        )
        totals, monthly = monthly_report(connection, filters, window, catalog)
        stats = totals.metrics(filters.basis)
        earlier = (
            monthly_report(connection, filters, previous, catalog)[0].metrics(
                filters.basis
            )
            if previous
            else None
        )
        capital = Capital(connection, filters, window.start, window.end)
        opening, opening_accounts, _ = capital.snapshot(
            capital.initial, window.start - DAY if window.start > MIN_DATE else MIN_DATE
        )
        points = []
        balances = capital.initial.copy()
        for segment in month_windows(window):
            key = segment.start.isoformat()[:7]
            for account, amount in capital.changes[key].items():
                balances[account] += amount
            closing, current_accounts, allocation = capital.snapshot(
                balances, segment.end
            )
            flow = monthly[key].metrics(filters.basis)
            points.append(
                {
                    **segment.model_dump(),
                    "values": {
                        **{
                            name: flow[name]
                            for name in (
                                "income",
                                "expense",
                                "passive",
                                "cash_flow",
                                "savings_rate",
                            )
                        },
                        **{
                            name: closing[name]
                            for name in ("net_worth", "assets", "liabilities")
                        },
                    },
                }
            )
        stats.update(closing)
        stats["net_worth_change"] = difference(
            closing["net_worth"], opening["net_worth"]
        )
        stats["liabilities_change"] = difference(
            closing["liabilities"], opening["liabilities"]
        )
        stats["net_worth_rate"] = (
            ratio(int(stats["net_worth_change"].value), int(opening["net_worth"].value))
            if stats["net_worth_change"].value is not None
            else stats["net_worth_change"]
        )
        changes = (
            {
                name: difference(stats[name], earlier[name])
                for name in (
                    "income",
                    "expense",
                    "passive",
                    "passive_received",
                    "cash_flow",
                )
            }
            if earlier
            else None
        )
        has_events = bool(
            connection.scalar(
                select(
                    exists(
                        select(events.c.id)
                        .join(journal_lines)
                        .where(
                            events.c.status == "posted",
                            events.c.effective_date <= window.end,
                            journal_lines.c.currency_code == filters.currency,
                        )
                    )
                )
            )
        )
    # An empty book's balance cards stay null. Flow zero means no relevant postings in the window.
    return {
        "filters": filters,
        "window": window,
        "previous_window": previous,
        "currencies": codes,
        "has_accounts": bool(codes),
        "has_events": has_events,
        "mixed_currencies": len(codes) > 1,
        "opening": opening,
        "metrics": stats,
        "previous": earlier,
        "change": changes,
        "accounts": current_accounts,
        "opening_accounts": opening_accounts,
        "monthly": points,
        "income_structure": breakdown(totals.income, catalog, totals.values["income"]),
        "expense_structure": breakdown(
            totals.expense, catalog, totals.values["expense"]
        ),
        "passive_sources": breakdown(totals.passive, catalog, totals.values["passive"]),
        "asset_structure": [
            {
                "code": kind,
                "name": {
                    "bank": "Банковские счета",
                    "cash": "Наличные",
                    "liability": "Счета обязательств",
                }[kind],
                "amount_minor": str(value),
                "share": fraction(value, sum(allocation.values())),
            }
            for kind, value in sorted(allocation.items())
        ],
    }


def detail(engine, filters, measure, limit, after):
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        catalog = read_categories(connection)
        validate_scope(connection, filters, catalog)
        window, _ = windows(connection, filters, date.today())
        if measure in ("asset", "liability"):
            capital = Capital(connection, filters, window.end, window.end)
            balances = capital.initial.copy()
            for account, amount in capital.changes[window.end.isoformat()[:7]].items():
                balances[account] += amount
            positive = measure == "asset"
            relevant = [
                key
                for key, owner in capital.account_ids.items()
                if (balances[owner] > 0 if positive else balances[owner] < 0)
            ]
            query = capital_entries(filters, window.end).where(
                journal_lines.c.account_id.in_(relevant)
            )
            amount = (
                journal_lines.c.amount_minor
                if positive
                else -journal_lines.c.amount_minor
            )
        else:
            facts = fact_rows(filters, window, catalog, measure).subquery()
            query = select(facts)
            amount = facts.c.amount_minor
            if measure in ("income", "passive"):
                amount = -amount
                if filters.basis == "cash_received":
                    tax = func.coalesce(
                        func.cast(
                            facts.c.withheld_minor,
                            ledger.journal_lines.c.amount_minor.type,
                        ),
                        0,
                    )
                    amount -= case((amount > 0, tax), else_=-tax)
            elif measure in ("expense", "fees"):
                amount = case((facts.c.cash, -amount), else_=amount)
            elif measure in ("principal_paid", "interest_paid"):
                amount = -amount
        source = query.add_columns(amount.label("contribution")).subquery()
        totals = select(
            source.c.id,
            source.c.effective_date,
            source.c.type,
            source.c.description,
            source.c.reversal_of,
            source.c.replacement_of,
            func.exact_sum(source.c.contribution).label("contribution_minor"),
        )
        if after is not None:
            day, event_id = after
            totals = totals.where(
                or_(
                    source.c.effective_date < day,
                    and_(source.c.effective_date == day, source.c.id < event_id),
                )
            )
        rows = (
            connection.execute(
                totals.group_by(source.c.id)
                .having(func.exact_sum(source.c.contribution) != "0")
                .order_by(source.c.effective_date.desc(), source.c.id.desc())
                .limit(limit + 1)
            )
            .mappings()
            .all()
        )
    return {
        "window": window,
        "currency": filters.currency,
        "items": [{**row, "date": row.effective_date} for row in rows[:limit]],
        "next_cursor": f"{rows[limit - 1].effective_date}:{rows[limit - 1].id}"
        if len(rows) > limit
        else None,
    }
