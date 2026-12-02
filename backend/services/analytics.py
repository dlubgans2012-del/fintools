"""Exact CA-FM-1.1 reporting directly from the posted journal."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from sqlalchemy import Integer, and_, case, exists, func, or_, select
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
    with localcontext(prec=50, rounding=ROUND_HALF_EVEN) as context:
        value = Decimal(numerator) / denominator
        # Formatting can append more decimal places than the division context.
        context.prec = max(context.prec, value.adjusted() + 14)
        return format(value.quantize(Decimal("0.000000000001")), "f")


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


def report_account_scope(command, event_type, account_id):
    # Both accounts participate in debt service, but a transfer fee
    # belongs to the paying account. Internal transfer amounts stay outside
    # the book's operating and financing flows.
    return or_(
        func.json_extract(command, "$.account_id") == account_id,
        and_(
            event_type.in_(("loan_draw", "loan_payment", "interest_payment")),
            func.json_extract(command, "$.related_account_id") == account_id,
        ),
    )


def first_history_date(connection, filters):
    lines = (
        select(func.min(events.c.effective_date))
        .join(journal_lines)
        .where(
            events.c.status == "posted",
            journal_lines.c.currency_code == filters.currency,
        )
    )
    zero = select(func.min(accounts.c.opening_zero_confirmed_on)).where(
        accounts.c.currency_code == filters.currency,
    )
    if filters.account:
        lines = lines.where(
            or_(
                journal_lines.c.account_id == filters.account,
                report_account_scope(events.c.command, events.c.type, filters.account),
            )
        )
        zero = zero.where(accounts.c.id == filters.account)
    return [
        day for query in (lines, zero) if (day := connection.scalar(query)) is not None
    ]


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
        return Window(
            start=min([today, *first_history_date(connection, filters)]), end=today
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


def fact_rows(
    filters,
    window,
    catalog,
    measure=None,
    *,
    all_currencies=False,
    known_at=None,
    source_currency=None,
):
    """One row per economically relevant journal line, using original metadata for reversals."""
    original = events.alias("reversed_event")
    raw = func.coalesce(original.c.command, events.c.command)
    event_type = func.coalesce(original.c.type, events.c.type)
    tax = func.json_extract(raw, "$.tax_minor")
    # Legacy journal commands can declare withholding without a basis flag.
    basis = func.coalesce(
        func.json_extract(raw, "$.salary_basis"), case((tax.is_not(None), "gross"))
    )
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
                        event_type == "salary",
                        "salary",
                    ),
                    else_="other",
                ),
            ),
        ),
        else_=income_category,
    )
    category_row = ledger.categories.alias("fact_category")
    income_source = case(
        (event_type == "salary", "active"), else_=category_row.c.income_source
    )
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
        journal_lines.c.currency_code,
        journal_lines.c.amount_minor,
        cash.label("cash"),
        category.label("category"),
        recognized_expense.label("expense"),
        income_source.label("income_source"),
        basis.label("income_basis"),
        func.json_extract(raw, "$.recurrence").label("recurrence"),
        tax.label("withheld_minor"),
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
            or_(
                recognized_income,
                recognized_expense,
                and_(cash, role.in_((*CASH_ROLES, *FINANCING))),
            ),
        )
    )
    if not all_currencies:
        query = query.where(journal_lines.c.currency_code == filters.currency)
    if source_currency:
        query = query.where(journal_lines.c.currency_code == source_currency)
    if known_at:
        query = query.where(events.c.posted_at <= known_at)
    if filters.kind:
        query = query.where(
            event_type == filters.kind
            if filters.kind != "reversal"
            else events.c.type == "reversal"
        )
    if filters.account:
        query = query.where(
            or_(
                and_(
                    event_type != "exchange",
                    report_account_scope(raw, event_type, filters.account),
                ),
                and_(
                    event_type == "exchange",
                    role == "fee",
                    func.coalesce(
                        func.json_extract(raw, "$.fee_account_id"),
                        func.json_extract(raw, "$.account_id"),
                    )
                    == filters.account,
                ),
            )
        )
    if filters.category:
        codes = (
            [filters.category]
            if filters.category_scope == "direct"
            else [
                code for code in catalog if filters.category in ancestors(catalog, code)
            ]
        )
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
    if measure in ("income", "passive"):
        query = query.where(recognized_income)
        if measure == "passive":
            query = query.where(income_source == "passive")
        if filters.basis == "accrual":
            query = query.where(basis == "gross")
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


def signed_withholding(facts):
    tax = func.coalesce(func.cast(facts.withheld_minor, Integer), 0)
    return case((facts.amount_minor < 0, tax), else_=-tax)


class Flows:
    def __init__(self):
        self.values = defaultdict(int)
        self.income = defaultdict(int)
        self.expense = defaultdict(int)
        self.passive = defaultdict(int)
        self.gross_unknown = defaultdict(int)
        self.has_postings = False

    def add(self, row, basis, factor=1):
        self.has_postings = True
        amount = int(row.amount_minor) * factor
        amounts = self.values
        if row.role == INCOME and not row.cash:
            gross = -amount
            disposable = gross - int(row.withholding) * factor
            value = disposable if basis == "cash_received" else gross
            source = row.income_source or "unclassified"
            source_key = "passive" if source == "passive" else f"{source}_income"
            recurrence = f"{row.recurrence or 'unknown_recurrence'}_income"
            if source == "passive":
                amounts["passive_received"] += disposable
            amounts["disposable_income"] += disposable
            if basis == "accrual" and row.income_basis != "gross":
                for key in ("income", source_key, recurrence):
                    self.gross_unknown[key] += value
            else:
                self.income[row.category] += value
                for key in ("income", source_key, recurrence):
                    amounts[key] += value
                if source == "passive":
                    self.passive[row.category] += value
        if row.expense:
            value = -amount if row.cash else amount
            amounts["expense"] += value
            self.expense[row.category] += value
            if row.role == "fee":
                amounts["fees"] += value
        if row.cash:
            if row.role in CASH_ROLES:
                amounts["cfo"] += amount
                if row.role != INCOME:
                    amounts["cash_consumption"] -= amount
            if row.role in FINANCING:
                amounts["cff"] += amount
            if row.role == "principal_repayment":
                amounts["principal_paid"] -= amount
            if row.role == "interest_payment":
                amounts["interest_paid"] -= amount

    def metrics(self, has_accounts=True):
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
        for name, unknown in self.gross_unknown.items():
            if unknown:
                result[name] = metric(
                    status="incomplete",
                    reason="missing_gross_income",
                    known=amounts[name],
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
        if self.gross_unknown["income"]:
            result["passive_share"] = metric(
                status="incomplete", reason="missing_gross_income"
            )
        elif (
            amounts["unclassified_income"] and result["passive_share"].value is not None
        ):
            result["passive_share"] = metric(
                result["passive_share"].value, "provisional", "unclassified_income"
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
        if not has_accounts and not self.has_postings:
            return {
                key: (
                    value
                    if value.status == "unavailable"
                    else metric(status="empty", reason="no_activity_scope")
                )
                for key, value in result.items()
            }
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
            created = datetime.fromisoformat(row.created_at).astimezone().date()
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
    facts = fact_rows(filters, window, catalog).subquery().c
    month = func.substr(facts.effective_date, 1, 7)
    income = and_(facts.role == INCOME, ~facts.cash)
    group = [
        month.label("month"),
        facts.role,
        facts.cash,
        facts.category,
        facts.expense,
        facts.income_source,
        facts.income_basis,
        facts.recurrence,
    ]
    sums = select(
        *group,
        func.exact_sum(facts.amount_minor).label("amount_minor"),
        func.exact_sum(case((income, signed_withholding(facts)), else_=0)).label(
            "withholding"
        ),
    ).group_by(*group)
    totals, monthly = Flows(), defaultdict(Flows)
    for row in connection.execute(sums):
        totals.add(row, filters.basis)
        monthly[row.month].add(row, filters.basis)
    return totals, monthly


def actual_expenses(connection, currency, window, catalog):
    filters = Filters(currency=currency, basis="cash_received")
    facts = fact_rows(filters, window, catalog, "expense").subquery()
    expense = case((facts.c.cash, -facts.c.amount_minor), else_=facts.c.amount_minor)
    return {
        category: int(value)
        for category, value in connection.execute(
            select(facts.c.category, func.exact_sum(expense)).group_by(facts.c.category)
        )
    }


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
    return metric(value)


def validate_scope(connection, filters, catalog):
    ledger.currency_record(connection, filters.currency)
    if filters.account:
        account = ledger.user_account(connection, filters.account)
        if account.currency_code != filters.currency:
            raise ledger.LedgerError("currency_mismatch")
    if filters.category and filters.category not in catalog:
        raise ledger.LedgerError("category_not_found", 404)


def has_comparable_history(connection, filters, before):
    relevant = [journal_lines.c.currency_code == filters.currency]
    if filters.account:
        relevant.append(journal_lines.c.account_id == filters.account)
    posted = (
        select(events.c.id)
        .join(journal_lines)
        .where(
            events.c.status == "posted", events.c.effective_date <= before, *relevant
        )
    )
    confirmed = select(accounts.c.id).where(
        accounts.c.currency_code == filters.currency,
        accounts.c.opening_zero_confirmed_on <= before,
    )
    if filters.account:
        confirmed = confirmed.where(accounts.c.id == filters.account)
    return bool(connection.scalar(select(or_(exists(posted), exists(confirmed)))))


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
        earlier = (
            monthly_report(connection, filters, previous, catalog)[0].metrics()
            if previous and has_comparable_history(connection, filters, previous.start)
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
            flow = monthly[key].metrics(has_accounts=bool(current_accounts))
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
        stats = totals.metrics(has_accounts=bool(current_accounts))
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
        if (
            changes
            and earlier["savings_rate"].value is not None
            and stats["savings_rate"].value is not None
        ):
            with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
                change = Decimal(stats["savings_rate"].value) - Decimal(
                    earlier["savings_rate"].value
                )
                changes["savings_rate"] = metric(format(change, "f"))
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
    # Zero activity is meaningful only in a scope represented by the book.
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
        if measure == "net_worth":
            capital = Capital(connection, filters, window.end, window.end)
            query = capital_entries(filters, window.end).where(
                journal_lines.c.account_id.in_(capital.account_ids)
            )
            amount = journal_lines.c.amount_minor
        elif measure in ("asset", "liability"):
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
                    amount -= signed_withholding(facts.c)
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
