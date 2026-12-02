"""Generate, validate and post the application's synthetic financial events."""

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from uuid import uuid4

from sqlalchemy import case, exists, func, insert, or_, select, update
from sqlalchemy.engine import Connection, Engine

from backend.api.ledger_schemas import (
    Account,
    AccountSnapshot,
    CreateAccount,
    EventDetail,
    EventInput,
    EventSummary,
    ExchangePreview,
    ReferenceData,
)
from backend.services.money import (
    DECIMAL_CONTEXT,
    canonical_decimal,
    parse_minor,
    validate_minor,
)
from backend.storage.database import immediate_transaction
from backend.storage.fx import settings as fx_settings
from backend.storage.ledger import (
    accounts,
    categories,
    currencies,
    events,
    journal_lines,
    requests,
)

ASSET_KINDS = ("bank", "cash")
USER_KINDS = (*ASSET_KINDS, "liability")

EXTRA_FIELDS = {
    "salary": {"category_code", "tax_minor", "salary_basis", "recurrence"},
    "other_income": {"category_code", "tax_minor", "salary_basis", "recurrence"},
    "expense": {"category_code"},
    "transfer": {"related_account_id", "fee_minor"},
    "exchange": {
        "related_account_id",
        "fee_minor",
        "received_minor",
        "exchange_rate",
        "fee_account_id",
    },
    "loan_draw": {"related_account_id"},
    "loan_payment": {"related_account_id", "interest_minor", "from_accrual"},
    "interest_payment": {"related_account_id", "from_accrual"},
    "refund": {"refund_of"},
}


class LedgerError(ValueError):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def execute_once(connection: Connection, key: str, command: dict, perform: Callable):
    digest = hashlib.sha256(
        json.dumps(command, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    previous = (
        connection.execute(select(requests).where(requests.c.key == key))
        .mappings()
        .one_or_none()
    )
    if previous:
        if previous.fingerprint != digest:
            raise LedgerError("idempotency_conflict", 409)
        return json.loads(previous.resource)
    result = perform()
    connection.execute(
        insert(requests).values(
            key=key,
            fingerprint=digest,
            resource=json.dumps(result),
        )
    )
    return result


def reference_data(engine: Engine) -> ReferenceData:
    with engine.connect() as connection:
        category_fields = select(
            categories.c.code,
            categories.c.name,
            categories.c.parent_code,
            categories.c.archived_at,
            categories.c.income_source,
        ).order_by(categories.c.name, categories.c.code)
        return ReferenceData(
            base_currency=connection.scalar(
                select(fx_settings.c.base_currency)
                .order_by(fx_settings.c.id.desc())
                .limit(1)
            ),
            currencies=connection.execute(
                select(currencies).order_by(currencies.c.code)
            )
            .mappings()
            .all(),
            expense_categories=connection.execute(
                category_fields.where(categories.c.kind == "expense")
            )
            .mappings()
            .all(),
            income_categories=connection.execute(
                category_fields.where(categories.c.kind == "income")
            )
            .mappings()
            .all(),
        )


def currency_record(connection, code, *, active=False):
    row = (
        connection.execute(select(currencies).where(currencies.c.code == code))
        .mappings()
        .one_or_none()
    )
    if row is None or (active and not row.active):
        raise LedgerError("invalid_currency")
    return row


def user_account(connection: Connection, account_id: str, writable: bool = False):
    account = (
        connection.execute(
            select(accounts).where(
                accounts.c.id == account_id, accounts.c.kind.in_(USER_KINDS)
            )
        )
        .mappings()
        .one_or_none()
    )
    if account is None:
        raise LedgerError("account_not_found", 404)
    if writable and account.archived_at:
        raise LedgerError("account_archived", 409)
    return account


def create_account(engine: Engine, payload: CreateAccount, key: str) -> Account:
    with immediate_transaction(engine) as connection:

        def create():
            currency_record(connection, payload.currency_code, active=True)
            account_id = uuid4().hex
            connection.execute(
                insert(accounts).values(
                    id=account_id, created_at=now(), **payload.model_dump()
                )
            )
            return account_id

        account_id = execute_once(
            connection, key, {"account": payload.model_dump()}, create
        )
        return account_view(connection, account_id)


def archive_account(engine: Engine, account_id: str) -> Account:
    with immediate_transaction(engine) as connection:
        account = user_account(connection, account_id)
        if not account.archived_at:
            connection.execute(
                update(accounts)
                .where(accounts.c.id == account_id)
                .values(archived_at=now())
            )
        return account_view(connection, account_id)


def active_openings(known_at=None):
    reversal = events.alias("opening_reversal")
    undo = select(reversal.c.id).where(reversal.c.reversal_of == events.c.id)
    query = select(
        func.json_extract(events.c.command, "$.account_id").label("account_id"),
        events.c.effective_date,
    ).where(events.c.type == "opening", events.c.status == "posted")
    if known_at:
        undo = undo.where(reversal.c.posted_at <= known_at)
        query = query.where(events.c.posted_at <= known_at)
    return query.where(~exists(undo))


def confirmed_initial(account, posted_on: date | None, as_of: date, known_at=None):
    if posted_on is not None and posted_on <= as_of:
        return "posted", posted_on
    zero_on = account.opening_zero_confirmed_on
    if zero_on is not None and zero_on <= as_of and zero_was_known(account, known_at):
        return "confirmed_zero", zero_on
    return "unknown", None


def zero_was_known(account, cutoff):
    recorded = account.opening_zero_recorded_at
    return cutoff is None or recorded is None or recorded <= cutoff


def confirm_opening_zero(
    engine: Engine, account_id: str, effective_date: date
) -> Account:
    require_posting_date(effective_date)
    with immediate_transaction(engine) as connection:
        account = user_account(connection, account_id, writable=True)
        existing = account.opening_zero_confirmed_on
        if existing != effective_date:
            if (
                existing is not None
                or connection.execute(
                    active_openings().where(
                        func.json_extract(events.c.command, "$.account_id")
                        == account_id
                    )
                ).first()
            ):
                raise LedgerError("opening_exists", 409)
            connection.execute(
                update(accounts)
                .where(accounts.c.id == account_id)
                .values(
                    opening_zero_confirmed_on=effective_date,
                    opening_zero_recorded_at=now(),
                )
            )
        return account_view(connection, account_id)


def account_view(connection: Connection, account_id: str) -> Account:
    account = user_account(connection, account_id)
    as_of = date.today()
    balance = signed_balance(connection, account_id, as_of)
    if account.kind == "liability":
        payable = connection.scalar(
            select(accounts.c.id).where(
                accounts.c.system_code == f"interest:{account_id}"
            )
        )
        if payable:
            balance += signed_balance(connection, payable, as_of)
        balance = -balance
    opening = connection.execute(
        active_openings().where(
            func.json_extract(events.c.command, "$.account_id") == account_id
        )
    ).one_or_none()
    status, effective_date = confirmed_initial(
        account, opening.effective_date if opening else None, as_of
    )
    return Account(
        **account,
        balance_minor=str(balance),
        opening_status=status,
        opening_date=effective_date,
    )


def signed_balance(connection: Connection, account_id: str, as_of: date) -> int:
    amounts = connection.scalars(
        select(journal_lines.c.amount_minor)
        .join(events)
        .where(
            journal_lines.c.account_id == account_id,
            events.c.status == "posted",
            events.c.effective_date <= as_of,
        )
    )
    return sum(amounts)


def account_snapshot(engine: Engine, as_of: date) -> AccountSnapshot:
    as_of = min(as_of, date.today())
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        rows = (
            connection.execute(
                select(accounts)
                .where(accounts.c.kind.in_((*USER_KINDS, "interest_payable")))
                .order_by(accounts.c.archived_at, accounts.c.created_at, accounts.c.id)
            )
            .mappings()
            .all()
        )
        openings = dict(connection.execute(active_openings()).all())
        signed = defaultdict(int)
        for account_id, amount in connection.execute(
            select(
                journal_lines.c.account_id, func.exact_sum(journal_lines.c.amount_minor)
            )
            .join(events)
            .join(accounts, accounts.c.id == journal_lines.c.account_id)
            .where(
                events.c.status == "posted",
                events.c.effective_date <= as_of,
                accounts.c.kind.in_((*USER_KINDS, "interest_payable")),
            )
            .group_by(journal_lines.c.account_id)
        ):
            signed[account_id] = int(amount)

    totals = defaultdict(lambda: [0, 0])
    visible = []
    incomplete = set()
    for row in rows:
        if row.kind == "interest_payable":
            # Attach the accrued interest balance to the user-facing loan.
            signed[row.system_code.removeprefix("interest:")] += signed[row.id]

    for row in rows:
        if row.kind == "interest_payable":
            continue
        balance = signed[row.id]
        bucket = totals[row.currency_code]
        bucket[0] += max(0, balance)
        bucket[1] += max(0, -balance)
        opening_status, opening_date = confirmed_initial(
            row, openings.get(row.id), as_of
        )
        if opening_status == "unknown":
            incomplete.add(row.currency_code)
        visible.append(
            Account(
                **row,
                balance_minor=str(-balance if row.kind == "liability" else balance),
                opening_status=opening_status,
                opening_date=opening_date,
            )
        )
    if not totals:
        totals["USD"]  # The empty, complete base-currency book has zero balances.
    return AccountSnapshot(
        as_of=as_of,
        accounts=visible,
        balances=[
            {
                "currency_code": code,
                "assets_minor": str(asset),
                "liabilities_minor": str(debt),
                "net_worth_minor": str(asset - debt),
                "opening_balances_complete": code not in incomplete,
            }
            for code, (asset, debt) in sorted(totals.items())
        ],
    )


def system_account(
    connection: Connection, currency: str, code: str, *, loan=None
) -> str:
    account_id = f"{currency}:{code}"
    if (
        connection.scalar(select(accounts.c.id).where(accounts.c.id == account_id))
        is None
    ):
        if loan is not None:
            name, kind = f"Начисленные проценты · {loan.name}", "interest_payable"
        elif code == "opening":
            name, kind = "Начальный капитал", "equity"
        elif code == "fx-clearing":
            name, kind = "Технический счёт обмена", "equity"
        else:
            name, kind = connection.execute(
                select(categories.c.name, categories.c.kind).where(
                    categories.c.code == code
                )
            ).one()
        connection.execute(
            insert(accounts).values(
                id=account_id,
                currency_code=currency,
                name=name,
                kind=kind,
                system_code=code,
                created_at=now(),
            )
        )
    return account_id


def require_event(connection: Connection, event_id: int):
    row = (
        connection.execute(select(events).where(events.c.id == event_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise LedgerError("event_not_found", 404)
    return row


def command_values(payload: EventInput):
    extra = payload.model_dump(exclude_none=True).keys() & {
        "related_account_id",
        "category_code",
        "fee_minor",
        "interest_minor",
        "from_accrual",
        "tax_minor",
        "salary_basis",
        "refund_of",
        "recurrence",
        "received_minor",
        "exchange_rate",
        "fee_account_id",
    }
    if extra - EXTRA_FIELDS.get(payload.type, set()):
        raise LedgerError("unexpected_event_fields")
    amount = parse_minor(payload.amount_minor)
    fee, interest, tax = [
        parse_minor(value) if value is not None else 0
        for value in (payload.fee_minor, payload.interest_minor, payload.tax_minor)
    ]
    if payload.salary_basis == "net_only" and payload.tax_minor is not None:
        raise LedgerError("net_salary_with_tax")
    if payload.salary_basis == "gross" and payload.tax_minor is None:
        raise LedgerError("gross_salary_tax_required")
    if min(fee, interest, tax) < 0 or (tax > 0 and tax > amount):
        raise LedgerError("invalid_amount")
    if payload.type != "opening" and (amount < 0 or (amount == 0 and not interest)):
        raise LedgerError("invalid_amount")
    if payload.type == "opening" and not amount:
        raise LedgerError("invalid_amount")
    if payload.type == "expense" and payload.category_code is None:
        raise LedgerError("category_required")
    if (payload.type == "refund") != (payload.refund_of is not None):
        raise LedgerError("refund_source_required")
    if payload.type in {
        "transfer",
        "exchange",
        "loan_draw",
        "loan_payment",
        "interest_payment",
    } and (
        not payload.related_account_id
        or payload.account_id == payload.related_account_id
    ):
        raise LedgerError("distinct_accounts_required")
    if payload.type == "loan_payment" and payload.from_accrual and not interest:
        raise LedgerError("invalid_amount")
    if payload.type == "exchange":
        if payload.received_minor is None or parse_minor(payload.received_minor) <= 0:
            raise LedgerError("exchange_received_required")
        if payload.fee_account_id and not fee:
            raise LedgerError("exchange_fee_required")
        if (
            payload.exchange_rate is not None
            and Decimal(canonical_decimal(payload.exchange_rate)) <= 0
        ):
            raise LedgerError("invalid_fx_rate")
    return amount, fee, interest, tax


def refund_category(
    connection: Connection, payload: EventInput, amount: int, currency: str
) -> str:
    original = require_event(connection, payload.refund_of)
    if (
        original.type != "expense"
        or original.status != "posted"
        or original.effective_date > payload.effective_date
    ):
        raise LedgerError("invalid_refund_source")
    if connection.scalar(
        select(events.c.id).where(events.c.reversal_of == original.id)
    ):
        raise LedgerError("invalid_refund_source")
    line = (
        connection.execute(
            select(journal_lines).where(
                journal_lines.c.event_id == original.id,
                journal_lines.c.role == "operating_expense",
                journal_lines.c.category_code.is_not(None),
            )
        )
        .mappings()
        .one()
    )
    if line.currency_code != currency:
        raise LedgerError("currency_mismatch")
    refunds = events.alias("refunds")
    refunded = -sum(
        connection.scalars(
            select(journal_lines.c.amount_minor)
            .join(refunds, refunds.c.id == journal_lines.c.event_id)
            .where(
                refunds.c.refund_of == original.id,
                refunds.c.status == "posted",
                journal_lines.c.role == "refund",
                journal_lines.c.category_code.is_not(None),
                ~exists(
                    select(events.c.id).where(events.c.reversal_of == refunds.c.id)
                ),
            )
        )
    )
    if amount > line.amount_minor - refunded:
        raise LedgerError("refund_exceeds_expense", 409)
    return line.category_code


def require_posting_date(effective_date: date) -> None:
    if effective_date > date.today():
        raise LedgerError("future_effective_date")


def generate_lines(
    connection: Connection,
    payload: EventInput,
    *,
    archived_ids: frozenset[str] = frozenset(),
    prior_category: str | None = None,
) -> list[dict]:
    require_posting_date(payload.effective_date)
    amount, fee, interest, tax = command_values(payload)
    kind = payload.type
    account = user_account(
        connection, payload.account_id, writable=payload.account_id not in archived_ids
    )
    currency = account.currency_code
    related = None
    if payload.related_account_id:
        related = user_account(
            connection,
            payload.related_account_id,
            writable=payload.related_account_id not in archived_ids,
        )
        if kind != "exchange" and currency != related.currency_code:
            raise LedgerError("currency_mismatch")
    required_kind = ("liability",) if kind == "interest_accrual" else ASSET_KINDS
    if kind != "opening" and account.kind not in required_kind:
        raise LedgerError("invalid_account_kind")
    if related and related.kind not in (
        ASSET_KINDS if kind in ("transfer", "exchange") else ("liability",)
    ):
        raise LedgerError("invalid_account_kind")

    category = payload.category_code
    if kind in ("salary", "other_income"):
        category = category or ("salary" if kind == "salary" else "other")
    if category:
        row = (
            connection.execute(select(categories).where(categories.c.code == category))
            .mappings()
            .one_or_none()
        )
        expected_kind = "expense" if kind == "expense" else "income"
        if row is None or row.kind != expected_kind:
            raise LedgerError("invalid_category")
        if kind == "salary" and row.income_source != "active":
            raise LedgerError("salary_category_not_active")
        if row.archived_at and category != prior_category:
            raise LedgerError("category_archived", 409)

    lines = []

    def line(account_id, value, role, category=None, *, code=currency):
        if value:
            lines.append(
                {
                    "account_id": account_id,
                    "currency_code": code,
                    "amount_minor": validate_minor(value),
                    "role": role,
                    "category_code": category,
                }
            )

    def category_line(code, value, role):
        if value:
            line(system_account(connection, currency, code), value, role, code)

    def interest_payable(loan):
        return system_account(connection, currency, f"interest:{loan.id}", loan=loan)

    if kind == "opening":
        if connection.execute(
            active_openings().where(
                func.json_extract(events.c.command, "$.account_id") == account.id
            )
        ).first():
            raise LedgerError("opening_exists", 409)
        if account.opening_zero_confirmed_on not in (None, payload.effective_date):
            raise LedgerError("opening_zero_date_mismatch", 409)
        if account.kind == "liability" and amount < 0:
            raise LedgerError("invalid_amount")
        # Interpret a positive opening debt as a credit on the liability account.
        signed = -amount if account.kind == "liability" else amount
        line(account.id, signed, "opening")
        line(system_account(connection, currency, "opening"), -signed, "opening")
    elif kind in ("salary", "other_income"):
        line(account.id, amount - tax, "operating_income")
        category_line(category, -amount, "operating_income")
        category_line("tax", tax, "tax")
    elif kind == "expense":
        line(account.id, -amount, "operating_expense")
        category_line(category, amount, "operating_expense")
    elif kind == "refund":
        code = refund_category(connection, payload, amount, currency)
        line(account.id, amount, "refund")
        category_line(code, -amount, "refund")
    elif kind == "transfer":
        line(account.id, -amount, "own_transfer")
        line(related.id, amount, "own_transfer")
        if fee:
            line(account.id, -fee, "fee")
            category_line("fees", fee, "fee")
    elif kind == "exchange":
        target = related.currency_code
        if currency == target:
            raise LedgerError("exchange_requires_distinct_currencies")
        received = parse_minor(payload.received_minor)
        if payload.exchange_rate is not None:
            exponent = (
                currency_record(connection, target).exponent
                - currency_record(connection, currency).exponent
            )
            with localcontext(DECIMAL_CONTEXT):
                implied = (
                    Decimal(amount).scaleb(exponent) * Decimal(payload.exchange_rate)
                ).to_integral_value()
            if implied != received:
                raise LedgerError("exchange_rate_mismatch")
        line(account.id, -amount, "fx_exchange")
        line(system_account(connection, currency, "fx-clearing"), amount, "fx_exchange")
        line(related.id, received, "fx_exchange", code=target)
        line(
            system_account(connection, target, "fx-clearing"),
            -received,
            "fx_exchange",
            code=target,
        )
        if fee:
            fee_account = account
            if payload.fee_account_id:
                fee_account = user_account(
                    connection,
                    payload.fee_account_id,
                    writable=payload.fee_account_id not in archived_ids,
                )
            if fee_account.kind not in ASSET_KINDS:
                raise LedgerError("invalid_account_kind")
            fee_code = fee_account.currency_code
            line(fee_account.id, -fee, "fee", code=fee_code)
            line(
                system_account(connection, fee_code, "fees"),
                fee,
                "fee",
                "fees",
                code=fee_code,
            )
    elif kind == "loan_draw":
        line(account.id, amount, "debt_draw")
        line(related.id, -amount, "debt_draw")
    elif kind == "interest_accrual":
        line(interest_payable(account), -amount, "interest_accrual")
        category_line("interest", amount, "interest_accrual")
    else:
        principal = amount if kind == "loan_payment" else 0
        paid_interest = amount if kind == "interest_payment" else interest
        if principal:
            if principal > -signed_balance(
                connection, related.id, payload.effective_date
            ):
                raise LedgerError("principal_exceeds_debt", 409)
            line(account.id, -principal, "principal_repayment")
            line(related.id, principal, "principal_repayment")
        if paid_interest:
            line(account.id, -paid_interest, "interest_payment")
            if payload.from_accrual:
                payable = interest_payable(related)
                if paid_interest > -signed_balance(
                    connection, payable, payload.effective_date
                ):
                    raise LedgerError("interest_exceeds_accrual", 409)
                line(payable, paid_interest, "interest_settlement")
            else:
                category_line("interest", paid_interest, "interest_payment")
    return lines


def preview_exchange(engine, payload: EventInput, event_id=None, confirmed=False):
    if payload.type != "exchange":
        raise LedgerError("exchange_required")
    # generate_lines uses the same validation as posting. Its temporary system
    # accounts are rolled back and never become part of the ledger.
    with immediate_transaction(engine) as connection:
        changes = defaultdict(int)
        permitted = frozenset()
        restored_ids = []
        if event_id is not None:
            original = require_replaceable_event(connection, event_id)
            permitted = correction_accounts(connection, original, payload, confirmed)
            if not connection.scalar(
                select(events.c.id).where(events.c.reversal_of == event_id)
            ):
                for account_id, amount in connection.execute(
                    select(journal_lines.c.account_id, journal_lines.c.amount_minor)
                    .join(accounts)
                    .where(
                        journal_lines.c.event_id == event_id,
                        original.effective_date <= payload.effective_date,
                        accounts.c.kind.in_(USER_KINDS),
                    )
                ):
                    changes[account_id] -= amount
                    restored_ids.append(account_id)
        for line in generate_lines(connection, payload, archived_ids=permitted):
            changes[line["account_id"]] += line["amount_minor"]
        source = user_account(connection, payload.account_id)
        target = user_account(connection, payload.related_account_id)
        fee_account = user_account(connection, payload.fee_account_id or source.id)
        balances = []
        visible_accounts = {row.id: row for row in (source, target, fee_account)}
        for account_id in dict.fromkeys(restored_ids):
            if account_id not in visible_accounts and changes[account_id]:
                visible_accounts[account_id] = user_account(connection, account_id)
        for account in visible_accounts.values():
            before = signed_balance(connection, account.id, payload.effective_date)
            delta = changes[account.id]
            balances.append(
                {
                    "account_id": account.id,
                    "name": account.name,
                    "currency_code": account.currency_code,
                    "before_minor": str(before),
                    "change_minor": str(delta),
                    "after_minor": str(before + delta),
                }
            )
        amount = parse_minor(payload.amount_minor)
        received = parse_minor(payload.received_minor)
        fee = parse_minor(payload.fee_minor) if payload.fee_minor is not None else None
        exponent = (
            currency_record(connection, source.currency_code).exponent
            - currency_record(connection, target.currency_code).exponent
        )
        with localcontext(DECIMAL_CONTEXT):
            ratio = Decimal(received).scaleb(exponent) / amount
            actual = format(ratio, "f")
            effective = None
            if fee is not None and fee_account.id in (source.id, target.id):
                paid = amount + (fee if fee_account.id == source.id else 0)
                credit = received - (fee if fee_account.id == target.id else 0)
                effective = format(Decimal(credit).scaleb(exponent) / paid, "f")
        connection.rollback()
        return ExchangePreview(
            effective_date=payload.effective_date,
            from_currency=source.currency_code,
            to_currency=target.currency_code,
            actual_rate=actual,
            effective_rate=effective,
            fee_status="unknown" if fee is None else "explicit" if fee else "none",
            fee_currency=fee_account.currency_code if fee else None,
            balances=balances,
        )


def post_lines(connection: Connection, event_id: int, lines: list[dict]) -> None:
    totals = defaultdict(int)
    for line in lines:
        totals[line["currency_code"]] += validate_minor(line["amount_minor"])
    if len(lines) < 2 or any(totals.values()):
        raise LedgerError("unbalanced_currency")
    connection.execute(
        insert(journal_lines),
        [
            dict(line, event_id=event_id, line_no=number)
            for number, line in enumerate(lines, 1)
        ],
    )
    connection.execute(
        update(events)
        .where(events.c.id == event_id)
        .values(status="posted", posted_at=now())
    )


def validate_debt_history(connection: Connection, *event_ids: int) -> None:
    """A backdated edit must leave each affected debt valid through later payments."""
    affected = select(journal_lines.c.account_id).where(
        journal_lines.c.event_id.in_(event_ids)
    )
    amounts = connection.execute(
        select(
            journal_lines.c.account_id,
            events.c.effective_date,
            journal_lines.c.amount_minor,
        )
        .join(events)
        .join(accounts, accounts.c.id == journal_lines.c.account_id)
        .where(
            journal_lines.c.account_id.in_(affected),
            events.c.status == "posted",
            accounts.c.kind.in_(("liability", "interest_payable")),
        )
    )
    daily = defaultdict(int)
    for account, day, amount in amounts:
        daily[account, day] += amount
    running = defaultdict(int)
    for account, day in sorted(daily):
        running[account] += daily[account, day]
        if running[account] > 0:
            raise LedgerError("invalid_debt_history", 409)


def create_event_row(
    connection: Connection,
    payload: EventInput,
    replacement_of=None,
    correction_reason=None,
) -> int:
    command_values(payload)
    if payload.type == "salary" and payload.salary_basis is None:
        basis = "gross" if payload.tax_minor is not None else "net_only"
        payload = payload.model_copy(update={"salary_basis": basis})
    return connection.scalar(
        insert(events)
        .values(
            type=payload.type,
            effective_date=payload.effective_date,
            description=payload.description,
            correction_reason=correction_reason,
            command=payload.model_dump_json(exclude_none=True),
            recorded_at=now(),
            status="draft",
            replacement_of=replacement_of,
            refund_of=payload.refund_of,
        )
        .returning(events.c.id)
    )


def create_event(
    engine: Engine, payload: EventInput, key: str, draft: bool
) -> EventDetail:
    with immediate_transaction(engine) as connection:

        def create():
            user_account(connection, payload.account_id, writable=True)
            if payload.related_account_id:
                user_account(connection, payload.related_account_id, writable=True)
            if payload.fee_account_id:
                user_account(connection, payload.fee_account_id, writable=True)
            if payload.refund_of:
                require_event(connection, payload.refund_of)
            event_id = create_event_row(connection, payload)
            if not draft:
                post_lines(connection, event_id, generate_lines(connection, payload))
                validate_debt_history(connection, event_id)
            return event_id

        event = payload.model_dump(
            mode="json",
            exclude={"salary_basis"} if payload.salary_basis is None else None,
        )
        command = {"event": event, "draft": draft}
        event_id = execute_once(connection, key, command, create)
        return event_detail(connection, event_id)


def post_event(engine: Engine, event_id: int) -> EventDetail:
    with immediate_transaction(engine) as connection:
        original = require_event(connection, event_id)
        if original.status == "draft":
            payload = EventInput.model_validate_json(original.command)
            post_lines(connection, event_id, generate_lines(connection, payload))
            validate_debt_history(connection, event_id)
        return event_detail(connection, event_id)


def reverse_event(connection: Connection, event_id: int, reason: str) -> int:
    original = require_event(connection, event_id)
    if original.status != "posted" or original.type == "reversal":
        raise LedgerError("event_cannot_be_reversed", 409)
    if connection.scalar(select(events.c.id).where(events.c.reversal_of == event_id)):
        raise LedgerError("event_already_reversed", 409)
    refunds = events.alias("active_refunds")
    if connection.scalar(
        select(refunds.c.id)
        .where(
            refunds.c.refund_of == event_id,
            refunds.c.status == "posted",
            ~exists(select(events.c.id).where(events.c.reversal_of == refunds.c.id)),
        )
        .limit(1)
    ):
        raise LedgerError("event_has_refunds", 409)
    reversal_id = connection.scalar(
        insert(events)
        .values(
            type="reversal",
            effective_date=original.effective_date,
            command="{}",
            correction_reason=reason,
            recorded_at=now(),
            status="draft",
            reversal_of=event_id,
        )
        .returning(events.c.id)
    )
    lines = [
        {
            "account_id": line.account_id,
            "currency_code": line.currency_code,
            "amount_minor": -line.amount_minor,
            "role": line.role,
            "category_code": line.category_code,
        }
        for line in connection.execute(
            select(journal_lines)
            .where(journal_lines.c.event_id == event_id)
            .order_by(journal_lines.c.line_no)
        )
    ]
    post_lines(connection, reversal_id, lines)
    return reversal_id


def reverse(engine: Engine, event_id: int, key: str, *, reason: str) -> EventDetail:
    with immediate_transaction(engine) as connection:

        def perform():
            reversal_id = reverse_event(connection, event_id, reason)
            validate_debt_history(connection, reversal_id)
            return reversal_id

        reversal_id = execute_once(
            connection, key, {"reverse": event_id, "reason": reason}, perform
        )
        return event_detail(connection, reversal_id)


def correction_accounts(
    connection: Connection, original, payload: EventInput, confirmed: bool
) -> frozenset[str]:
    previous = EventInput.model_validate_json(original.command)
    old_ids = (
        previous.account_id,
        previous.related_account_id,
        previous.fee_account_id,
    )
    new_ids = (payload.account_id, payload.related_account_id, payload.fee_account_id)
    if new_ids != old_ids:
        if not confirmed:
            raise LedgerError("correction_account_change_unconfirmed", 409)
        old_currency = user_account(connection, previous.account_id).currency_code
        if user_account(connection, payload.account_id).currency_code != old_currency:
            raise LedgerError("correction_currency_change", 409)

    if previous.type != payload.type:
        return frozenset()

    permitted = set()
    for before, after in zip(old_ids, new_ids, strict=True):
        if after is None or after != before:
            continue
        account = user_account(connection, after)
        if account.archived_at:
            archive_date = (
                datetime.fromisoformat(account.archived_at).astimezone().date()
            )
            if (
                payload.effective_date != original.effective_date
                and payload.effective_date > archive_date
            ):
                raise LedgerError("correction_after_archive", 409)
            permitted.add(after)
    return frozenset(permitted)


def require_replaceable_event(connection, event_id):
    original = require_event(connection, event_id)
    if original.status != "posted" or original.type == "reversal":
        raise LedgerError("event_cannot_be_reversed", 409)
    if connection.scalar(
        select(events.c.id).where(events.c.replacement_of == event_id)
    ):
        raise LedgerError("event_already_replaced", 409)
    return original


def correct(
    engine: Engine,
    event_id: int,
    payload: EventInput,
    key: str,
    *,
    reason: str,
    confirm_account_change: bool = False,
):
    with immediate_transaction(engine) as connection:

        def perform():
            original = require_replaceable_event(connection, event_id)
            archived_ids = correction_accounts(
                connection, original, payload, confirm_account_change
            )
            reversal_id = connection.scalar(
                select(events.c.id).where(events.c.reversal_of == event_id)
            )
            if reversal_id is None:
                reversal_id = reverse_event(connection, event_id, reason)
            replacement_id = create_event_row(
                connection, payload, replacement_of=event_id, correction_reason=reason
            )
            prior_category = connection.scalar(
                select(journal_lines.c.category_code).where(
                    journal_lines.c.event_id == event_id,
                    journal_lines.c.role.in_(("operating_income", "operating_expense")),
                    journal_lines.c.category_code.is_not(None),
                )
            )
            post_lines(
                connection,
                replacement_id,
                generate_lines(
                    connection,
                    payload,
                    archived_ids=archived_ids,
                    prior_category=prior_category,
                ),
            )
            validate_debt_history(connection, reversal_id, replacement_id)
            return [reversal_id, replacement_id]

        command = {
            "correct": event_id,
            "replacement": payload.model_dump(mode="json"),
            "reason": reason,
            "confirm_account_change": confirm_account_change,
        }
        reversal_id, replacement_id = execute_once(connection, key, command, perform)
        return {
            "reversal": event_detail(connection, reversal_id),
            "replacement": event_detail(connection, replacement_id),
        }


def event_query(account_id: str | None = None):
    reversal = events.alias("reversal")
    replacement = events.alias("replacement")
    original = events.alias("original")
    command = func.coalesce(original.c.command, events.c.command)
    primary = accounts.alias("primary_account")
    related = accounts.alias("related_account")
    source = (
        events.outerjoin(reversal, reversal.c.reversal_of == events.c.id)
        .outerjoin(replacement, replacement.c.replacement_of == events.c.id)
        .outerjoin(original, original.c.id == events.c.reversal_of)
        .outerjoin(primary, primary.c.id == func.json_extract(command, "$.account_id"))
        .outerjoin(
            related, related.c.id == func.json_extract(command, "$.related_account_id")
        )
    )
    query = select(
        events,
        reversal.c.id.label("reversed_by"),
        replacement.c.id.label("replaced_by"),
        primary.c.name.label("account_name"),
        related.c.name.label("related_account_name"),
        primary.c.currency_code.label("currency_code"),
        func.json_extract(command, "$.amount_minor").label("amount_minor"),
        func.json_extract(command, "$.received_minor").label("received_minor"),
        case(
            (
                func.json_extract(command, "$.type") == "exchange",
                related.c.currency_code,
            )
        ).label("received_currency"),
        func.coalesce(
            func.json_extract(command, "$.salary_basis"),
            case(
                (
                    func.json_extract(command, "$.type") == "salary",
                    case(
                        (
                            func.json_extract(command, "$.tax_minor").is_not(None),
                            "gross",
                        )
                    ),
                ),
            ),
        ).label("salary_basis"),
    ).select_from(source)
    if account_id:
        query = query.where(
            or_(
                primary.c.id == account_id,
                related.c.id == account_id,
                func.json_extract(command, "$.fee_account_id") == account_id,
            )
        )
    return query


def event_history(
    engine: Engine,
    *,
    account_id=None,
    start=None,
    end_exclusive=None,
    kind=None,
    limit=50,
    offset=0,
) -> list[EventSummary]:
    query = event_query(account_id)
    if start and end_exclusive and start >= end_exclusive:
        raise LedgerError("invalid_date_range")
    if start:
        query = query.where(events.c.effective_date >= start)
    if end_exclusive:
        query = query.where(events.c.effective_date < end_exclusive)
    if kind:
        query = query.where(events.c.type == kind)
    with engine.connect() as connection:
        return [
            EventSummary(**row)
            for row in connection.execute(
                query.order_by(
                    events.c.effective_date.desc(),
                    events.c.id.desc(),
                )
                .limit(limit)
                .offset(offset)
            ).mappings()
        ]


def event_detail(connection: Connection, event_id: int) -> EventDetail:
    row = (
        connection.execute(event_query().where(events.c.id == event_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise LedgerError("event_not_found", 404)
    lines = connection.execute(
        select(journal_lines, accounts.c.name.label("account_name"))
        .join(accounts, accounts.c.id == journal_lines.c.account_id)
        .where(journal_lines.c.event_id == event_id)
        .order_by(journal_lines.c.line_no)
    ).mappings()
    detail = dict(row)
    detail["command"] = (
        EventInput.model_validate_json(row.command) if row.type != "reversal" else None
    )
    if row.type == "exchange" and row.status == "posted":
        exponent = (
            currency_record(connection, row.currency_code).exponent
            - currency_record(connection, row.received_currency).exponent
        )
        with localcontext(DECIMAL_CONTEXT):
            ratio = Decimal(row.received_minor).scaleb(exponent) / Decimal(
                row.amount_minor
            )
        detail["actual_exchange_rate"] = format(ratio, "f")
    return EventDetail(
        **detail,
        lines=[dict(line, amount_minor=str(line.amount_minor)) for line in lines],
    )


def read_event(engine: Engine, event_id: int) -> EventDetail:
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        return event_detail(connection, event_id)
