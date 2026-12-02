"""Consolidate the existing journal without replacing its native-currency views."""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, localcontext

from sqlalchemy import case, func, select

from backend.api.analytics_schemas import Filters, Window
from backend.services import analytics, fx, ledger
from backend.services.category_catalog import read_categories
from backend.services.money import DECIMAL_CONTEXT, MoneyError
from backend.storage.ledger import accounts, currencies, events, journal_lines

RATIO_KEYS = {"savings_rate", "passive_share", "passive_coverage"}
FLOW_DEPENDENCIES = {
    "cash_flow": {"cfo", "cfi", "cff"},
    "savings_amount": {"disposable_income", "cash_consumption"},
    "savings_rate": {"disposable_income", "cash_consumption"},
    "passive_share": {"passive", "income", "unclassified_income"},
    "passive_coverage": {"passive_received", "cash_consumption"},
}
POLICY = "CA-FM-1.1/FX-1"


def minor(value):
    rounded = value.to_integral_value()
    if rounded.adjusted() >= DECIMAL_CONTEXT.prec:
        raise MoneyError("fx_valuation_precision")
    return str(int(rounded))


def total_decimals(values):
    """Preserve all finite conversion terms when adding unlike magnitudes."""
    values = [value for value in values if value]
    if not values:
        return Decimal(0)
    digits = max(value.adjusted() for value in values)
    scale = min(value.as_tuple().exponent for value in values)
    with localcontext() as addition:
        addition.prec = max(addition.prec, digits - scale + len(str(len(values))) + 1)
        return sum(values, Decimal(0))


def amount_metric(value, missing=(), *, stale=False):
    if missing:
        return {
            "value": None,
            "known_subtotal": minor(value),
            "status": "incomplete",
            "reason": missing,
        }
    return {
        "value": minor(value),
        "known_subtotal": None,
        "status": "stale" if stale else "ok",
        "reason": [],
    }


class Conversion:
    def __init__(self, rates, base, exponents):
        self.rates = rates
        self.base = base
        self.exponents = exponents
        self.missing = set()
        self.selected = set()

    def at(self, code, day):
        quote = self.rates.resolve(code, self.base, day)
        self.selected.update(row.id for row in quote.evidence)
        if quote.value is None:
            self.missing.add((code, self.base, day, quote.status))
        return quote

    def amount(self, value, code, day):
        # A zero position is exactly zero without a quote.
        if not value:
            return Decimal(0), None
        quote = self.at(code, day)
        if quote.value is None:
            return None, quote
        power = self.exponents[self.base] - self.exponents[code]
        return Decimal(value).scaleb(power) * quote.value, quote


class Journal:
    def __init__(self, connection, window, cutoff, chosen):
        self.cutoff = cutoff
        self.rows = {}
        owners = {}
        for row in connection.execute(
            select(accounts)
            .where(
                accounts.c.kind.in_((*ledger.USER_KINDS, "interest_payable")),
                accounts.c.created_at <= cutoff,
            )
            .order_by(accounts.c.name, accounts.c.id)
        ).mappings():
            owner = (
                row.system_code.removeprefix("interest:")
                if row.kind == "interest_payable"
                else row.id
            )
            if chosen is not None and owner != chosen:
                continue
            owners[row.id] = owner
            if row.kind != "interest_payable":
                self.rows[owner] = row
        self.openings = dict(connection.execute(ledger.active_openings(cutoff)).all())
        self.starting = defaultdict(int)
        self.by_day = defaultdict(lambda: defaultdict(int))
        self.components = defaultdict(lambda: defaultdict(int))
        self.first = {}
        if not owners:
            return
        when = events.c.effective_date
        day = case((when < window.start, None), else_=when)
        component = case(
            (journal_lines.c.role == "fx_exchange", "execution"),
            (journal_lines.c.role == "fee", "fees"),
            (journal_lines.c.role == "opening", "openings"),
            else_="operations",
        )
        query = (
            select(
                journal_lines.c.account_id,
                day,
                component,
                func.min(when),
                func.exact_sum(journal_lines.c.amount_minor),
            )
            .join(events)
            .where(
                events.c.status == "posted",
                events.c.posted_at <= cutoff,
                when <= window.end,
                journal_lines.c.account_id.in_(owners),
            )
            .group_by(journal_lines.c.account_id, day, component)
        )
        for key, day_value, part, earliest, total in connection.execute(query):
            owner = owners[key]
            self.first[owner] = min(self.first.get(owner, earliest), earliest)
            value = int(total)
            if day_value is None:
                self.starting[owner] += value
            else:
                self.by_day[day_value][owner] += value
                self.components[(day_value, self.rows[owner].currency_code)][part] += (
                    value
                )

    def snapshot(self, day, balances, conversion, *, with_accounts=False):
        incomplete = defaultdict(set)
        stale = defaultdict(bool)
        details, per_currency = (
            [],
            defaultdict(lambda: [0, 0, 0]),
        )
        count = covered = 0
        for key, row in self.rows.items():
            created = datetime.fromisoformat(row.created_at).astimezone().date()
            known_zero = (
                row.opening_zero_confirmed_on
                if ledger.zero_was_known(row, self.cutoff)
                else None
            )
            first = min(
                created,
                self.first.get(key, created),
                known_zero or created,
            )
            if first > day:
                continue
            count += 1
            signed = balances[key]
            opening, _ = ledger.confirmed_initial(
                row, self.openings.get(key), day, self.cutoff
            )
            converted, quote = conversion.amount(signed, row.currency_code, day)
            available = converted is not None and opening != "unknown"
            bucket = "assets" if signed >= 0 else "liabilities"
            affected = (bucket, "net_worth")
            ratio = per_currency[row.currency_code]
            ratio[0 if signed >= 0 else 1] += abs(signed)
            if not available:
                ratio[2] += 1
                reason = []
                if opening == "unknown":
                    reason.append("opening_balances_unknown")
                if converted is None:
                    reason.append(
                        "stale_fx" if quote.status == "stale" else "missing_fx"
                    )
                for item in affected:
                    incomplete[item].update(reason)
                if opening == "unknown" and row.kind != "liability":
                    # An unknown opening can flip the sign of a cash account.
                    incomplete["assets"].add("opening_balances_unknown")
                    incomplete["liabilities"].add("opening_balances_unknown")
            else:
                covered += 1
            if quote and quote.status == "stale" and converted is not None:
                for item in affected:
                    stale[item] = True
            if with_accounts:
                details.append(
                    {
                        "id": key,
                        "name": row.name,
                        "kind": row.kind,
                        "currency": row.currency_code,
                        "archived": row.archived_at is not None
                        and row.archived_at <= self.cutoff,
                        "opening_status": opening,
                        "native_minor": str(
                            -signed if row.kind == "liability" else signed
                        ),
                        "base_minor": minor(
                            -converted if row.kind == "liability" else converted
                        )
                        if available
                        else None,
                        "known_base_minor": minor(
                            -converted if row.kind == "liability" else converted
                        )
                        if converted is not None
                        else None,
                        "quote": quote.view() if quote else None,
                    }
                )
        structure = []
        valued = {}
        for code, (assets, debt, _) in per_currency.items():
            # Aggregate native minor units before converting each exposure.
            valued[code] = tuple(
                conversion.amount(balance, code, day)[0] or Decimal(0)
                for balance in (assets, debt, assets - debt)
            )
        totals = dict(
            zip(
                ("assets", "liabilities", "net_worth"),
                (
                    total_decimals(currency[index] for currency in valued.values())
                    for index in range(3)
                ),
                strict=True,
            )
        )
        for code, (assets, debt, missing) in sorted(per_currency.items()):
            valued_assets, valued_debt, valued_net = valued[code]
            total_assets, total_debt = totals["assets"], totals["liabilities"]
            structure.append(
                {
                    "currency": code,
                    "assets_minor": str(assets),
                    "liabilities_minor": str(debt),
                    "net_minor": str(assets - debt),
                    "base_assets_minor": minor(valued_assets) if not missing else None,
                    "base_liabilities_minor": minor(valued_debt)
                    if not missing
                    else None,
                    "base_net_minor": minor(valued_net) if not missing else None,
                    "asset_share": analytics.fraction(valued_assets, total_assets)
                    if not incomplete and total_assets
                    else None,
                    "liability_share": analytics.fraction(valued_debt, total_debt)
                    if not incomplete and total_debt
                    else None,
                    "unvalued_count": missing,
                }
            )
        result = {
            name: amount_metric(value, sorted(incomplete[name]), stale=stale[name])
            for name, value in totals.items()
        }
        if not count:
            result = {
                name: {
                    "value": None,
                    "status": "empty",
                    "known_subtotal": None,
                    "reason": ["no_accounts_at_date"],
                }
                for name in totals
            }
        return (
            result,
            totals["net_worth"],
            details,
            structure,
            {"positions": count, "valued": covered},
        )

    def bridge(self, opening_day, end, conversion, opening, closing, complete):
        by_currency = defaultdict(int)
        for key, amount in self.starting.items():
            by_currency[self.rows[key].currency_code] += amount
        components = {
            key: Decimal(0)
            for key in ("operations", "openings", "execution", "fees", "revaluation")
        }
        prior_day = defaultdict(lambda: opening_day)
        missing = False
        stale = False

        def convert(amount, code, day):
            nonlocal missing, stale
            result, rate = conversion.amount(amount, code, day)
            missing |= result is None
            stale |= rate is not None and rate.status == "stale"
            return result if result is not None else Decimal(0)

        for (day, code), changes in sorted(self.components.items()):
            held = by_currency[code]
            components["revaluation"] += convert(held, code, day) - convert(
                held, code, prior_day[code]
            )
            for label, movement in changes.items():
                components[label] += convert(movement, code, day)
                by_currency[code] += movement
            prior_day[code] = day
        for code, held in by_currency.items():
            components["revaluation"] += convert(held, code, end) - convert(
                held, code, prior_day[code]
            )
        complete = complete and not missing
        displayed = {
            key: minor(value) if complete else None for key, value in components.items()
        }
        displayed_opening = minor(opening) if complete else None
        displayed_closing = minor(closing) if complete else None
        displayed_change = (
            int(displayed_closing) - int(displayed_opening) if complete else None
        )
        # Reconcile the same rounded endpoints shown in the report.
        raw_residual = total_decimals(
            (
                closing,
                opening.copy_negate(),
                *(value.copy_negate() for value in components.values()),
            )
        )
        if complete and abs(raw_residual) > Decimal("0.5"):
            raise MoneyError("fx_valuation_precision")
        return {
            "status": "incomplete" if not complete else "stale" if stale else "ok",
            "start_minor": displayed_opening,
            "end_minor": displayed_closing,
            "change_minor": str(displayed_change) if complete else None,
            "components": displayed,
            "rounding_minor": str(
                displayed_change - sum(int(value) for value in displayed.values())
            )
            if complete
            else None,
            "calculation_residual": format(raw_residual, "f") if complete else None,
        }


def affected_metrics(row, basis):
    contribution = analytics.Flows()
    contribution.add(row, basis)
    keys = {
        key
        for group in (contribution.values, contribution.gross_unknown)
        for key, value in group.items()
        if value
    }
    return keys | {key for key, inputs in FLOW_DEPENDENCIES.items() if keys & inputs}


def consolidated_flows(
    connection, filters, window, cutoff, conversion, catalog, source_currency
):
    facts = (
        analytics.fact_rows(
            filters,
            window,
            catalog,
            all_currencies=True,
            known_at=cutoff,
            source_currency=source_currency,
        )
        .subquery()
        .c
    )
    income = (facts.role == analytics.INCOME) & ~facts.cash
    group = [
        facts.effective_date,
        facts.currency_code,
        facts.role,
        facts.cash,
        facts.category,
        facts.expense,
        facts.income_source,
        facts.income_basis,
        facts.recurrence,
    ]
    query = select(
        *group,
        func.exact_sum(facts.amount_minor).label("amount_minor"),
        func.exact_sum(
            case((income, analytics.signed_withholding(facts)), else_=0)
        ).label("withholding"),
    ).group_by(*group)
    totals = analytics.Flows()
    points = defaultdict(analytics.Flows)
    missing_months = defaultdict(lambda: defaultdict(set))
    stale_months = defaultdict(set)
    for row in connection.execute(query):
        if int(row.amount_minor) == 0 and int(row.withholding) == 0:
            continue
        month = row.effective_date.isoformat()[:7]
        rate = conversion.at(row.currency_code, row.effective_date)
        if rate.value is None:
            reason = "stale_fx" if rate.status == "stale" else "missing_fx"
            for metric in affected_metrics(row, filters.basis):
                missing_months[month][metric].add(reason)
            continue
        if rate.status == "stale":
            stale_months[month].update(affected_metrics(row, filters.basis))
        factor = rate.value.scaleb(
            conversion.exponents[conversion.base]
            - conversion.exponents[row.currency_code]
        )
        totals.add(row, filters.basis, factor)
        points[month].add(row, filters.basis, factor)
    return totals, points, missing_months, stale_months


def flow_view(flows, missing, stale, has_accounts):
    output = {}
    for name, result in flows.metrics(has_accounts=has_accounts).items():
        if result.status == "unavailable":
            continue
        missing_reasons = missing.get(name, ())
        reasons = set(missing_reasons)
        if result.reason:
            reasons.add(result.reason)
        if name in RATIO_KEYS:
            status = result.status
            if name in stale and result.value is not None:
                reasons.add("stale_fx")
                if status == "ok":
                    status = "stale"
            output[name] = {
                "value": result.value if not missing_reasons else None,
                "known_subtotal": None,
                "status": "incomplete" if missing_reasons else status,
                "reason": sorted(reasons),
            }
        elif result.value is not None:
            output[name] = amount_metric(
                Decimal(result.value), sorted(missing_reasons), stale=name in stale
            )
        else:
            output[name] = {
                "value": None,
                "known_subtotal": minor(Decimal(result.known_subtotal))
                if result.known_subtotal is not None
                else None,
                "status": "incomplete" if missing_reasons else result.status,
                "reason": sorted(reasons),
            }
    return output


def report(engine, query):
    cutoff = fx.timestamp(query.known_at)
    with engine.connect() as connection, localcontext(DECIMAL_CONTEXT):
        connection.exec_driver_sql("BEGIN")
        policy = fx.read_policy(connection, cutoff)
        base = query.base_currency or policy.base_currency
        ledger.currency_record(connection, base)
        if query.source_currency:
            ledger.currency_record(connection, query.source_currency)
        catalog = read_categories(connection)
        if query.category and query.category not in catalog:
            raise ledger.LedgerError("category_not_found", 404)
        if query.account:
            ledger.user_account(connection, query.account)
        filters = Filters(
            period=query.period,
            start=query.start,
            end=query.end,
            basis=query.basis,
            currency=base,
            account=query.account,
            category=query.category,
            category_scope=query.category_scope,
            kind=query.kind,
        )
        today = date.today()
        if query.period == "all":
            if query.start is not None or query.end is not None:
                raise ledger.LedgerError("custom_period_required")
            first = select(func.min(events.c.effective_date)).where(
                events.c.status == "posted", events.c.posted_at <= cutoff
            )
            zero = select(func.min(accounts.c.opening_zero_confirmed_on)).where(
                accounts.c.created_at <= cutoff,
                accounts.c.opening_zero_recorded_at.is_(None)
                | (accounts.c.opening_zero_recorded_at <= cutoff),
            )
            if query.account:
                first = first.where(
                    events.c.id.in_(
                        select(journal_lines.c.event_id).where(
                            journal_lines.c.account_id == query.account
                        )
                    )
                )
                zero = zero.where(accounts.c.id == query.account)
            start = min(
                day
                for day in (connection.scalar(first), connection.scalar(zero), today)
                if day is not None
            )
            window = Window(start=start, end=today)
        else:
            window, _ = analytics.windows(connection, filters, today)
        exponents = dict(
            connection.execute(select(currencies.c.code, currencies.c.exponent)).all()
        )
        conversion = Conversion(
            fx.RateBook(connection, policy, window.end, cutoff, query.mode),
            base,
            exponents,
        )
        journal = Journal(connection, window, cutoff, query.account)
        balances = journal.starting.copy()
        opening_day = (
            window.start - analytics.DAY
            if window.start > analytics.MIN_DATE
            else analytics.MIN_DATE
        )
        opening, opening_value, _, _, _ = journal.snapshot(
            opening_day, balances, conversion
        )
        totals, points, missing, stale = consolidated_flows(
            connection,
            filters,
            window,
            cutoff,
            conversion,
            catalog,
            query.source_currency,
        )
        movements = iter(sorted(journal.by_day.items()))
        pending = next(movements, None)
        history = []
        for interval in analytics.month_windows(window):
            while pending is not None and pending[0] <= interval.end:
                for account_id, amount in pending[1].items():
                    balances[account_id] += amount
                pending = next(movements, None)
            last = interval.end == window.end
            current, value, details, structure, coverage = journal.snapshot(
                interval.end, balances, conversion, with_accounts=last
            )
            month = interval.start.isoformat()[:7]
            flows = flow_view(
                points[month], missing[month], stale[month], coverage["positions"] > 0
            )
            history.append(
                {
                    "start": interval.start,
                    "end": interval.end,
                    "capital": current,
                    "structure": structure,
                    "flows": flows,
                }
            )
        complete = (
            opening["net_worth"]["status"] in ("ok", "stale", "empty")
            and current["net_worth"]["value"] is not None
        )
        bridge = journal.bridge(
            opening_day, window.end, conversion, opening_value, value, complete
        )
        event_ids = None
        if query.include_inputs:
            inputs = select(events.c.id).where(
                events.c.status == "posted",
                events.c.posted_at <= cutoff,
                events.c.effective_date <= window.end,
            )
            if query.account:
                inputs = inputs.where(
                    events.c.id.in_(
                        select(journal_lines.c.event_id).where(
                            journal_lines.c.account_id == query.account,
                        )
                    )
                )
            event_ids = list(connection.scalars(inputs.order_by(events.c.id)))
        missing_metrics = defaultdict(set)
        for month_missing in missing.values():
            for metric, reasons in month_missing.items():
                missing_metrics[metric].update(reasons)
        return {
            "currency": base,
            "exponent": exponents[base],
            "window": window,
            "known_at": cutoff,
            "recalculated": query.known_at is None,
            "method": POLICY,
            "policy_id": policy.id,
            "basis": filters.basis,
            "mode": query.mode,
            "flow_filters": {
                "source_currency": query.source_currency,
                "category": query.category,
                "category_scope": query.category_scope,
                "kind": query.kind,
            },
            "opening": opening,
            "capital": current,
            "flows": flow_view(
                totals,
                missing_metrics,
                set().union(*stale.values()),
                coverage["positions"] > 0,
            ),
            "accounts": details,
            "structure": structure,
            "coverage": coverage,
            "history": history,
            "bridge": bridge,
            "missing_pairs": [
                {
                    "from_currency": code,
                    "to_currency": target,
                    "on": day,
                    "reason": reason,
                }
                for code, target, day, reason in sorted(conversion.missing)
            ],
            "quote_ids": sorted(conversion.selected),
            "event_ids": event_ids,
            "stale_quotes": [
                {"from_currency": a, "to_currency": b, "on": day, **rate.view()}
                for (a, b, day), rate in sorted(conversion.rates.cache.items())
                if rate.status == "stale"
            ],
        }
