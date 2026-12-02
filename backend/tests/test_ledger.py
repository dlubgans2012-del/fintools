import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, MetaData, Table, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError, StatementError

from backend.api.ledger_schemas import CreateAccount, EventInput
from backend.config import ROOT, Config
from backend.main import create_app
from backend.services import ledger
from backend.services.money import MAX_MINOR, DecimalText, MoneyError, round_money
from backend.storage.database import immediate_transaction, make_engine, migrate
from backend.storage.ledger import journal_lines

FIXTURES = ROOT / "docs/financial_methodology/docs/13_financial_test_cases.json"
CASES = {
    row["id"]: row for row in json.loads(FIXTURES.read_text(encoding="utf-8"))["cases"]
}
DAY = "2025-01-01"
BASE = "/api/v1/ledger"
SYNTHETIC = {"X-Capital-Atlas-Data": "synthetic"}


@pytest.fixture
def engine(tmp_path):
    engine = make_engine(Config(data_dir=tmp_path))
    try:
        migrate(engine)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def client(tmp_path):
    with TestClient(
        create_app(Config(data_dir=tmp_path), frontend_dir=tmp_path),
        base_url="http://localhost",
    ) as client:
        yield client


def headers(key=None):
    return dict(SYNTHETIC, **{"Idempotency-Key": key or uuid4().hex})


def account(engine, name, kind="bank", currency="USD"):
    return ledger.create_account(
        engine, CreateAccount(name=name, kind=kind, currency_code=currency), uuid4().hex
    ).id


def event(
    engine, kind, account_id, amount, related=None, *, day=DAY, draft=False, **fields
):
    payload = EventInput(
        type=kind,
        effective_date=day,
        amount_minor=amount,
        account_id=account_id,
        related_account_id=related,
        **fields,
    )
    return ledger.create_event(engine, payload, uuid4().hex, draft)


def snapshot(engine):
    result = ledger.account_snapshot(engine, date(2025, 2, 2))
    return {a.id: a.balance_minor for a in result.accounts}, result.balances[0]


def statement(engine):
    """Use booked account classes, including negative adjustments to expenses."""
    with engine.connect() as connection:
        rows = connection.execute(
            text("""
            SELECT a.kind, l.amount_minor FROM journal_lines AS l
            JOIN accounts AS a ON a.id = l.account_id
            JOIN financial_events AS e ON e.id = l.event_id
            WHERE e.status = 'posted' AND a.kind IN ('income', 'expense')
        """)
        )
        income = expense = 0
        for kind, value in rows:
            if kind == "income":
                income -= value
            else:
                expense += value
    return str(income), str(expense)


@pytest.mark.parametrize("case_id", ["ACC001", "ACC002"])
def test_transfer_oracle(engine, case_id):
    data, expected = CASES[case_id]["input"], CASES[case_id]["expected"]
    source, target = account(engine, "Банк"), account(engine, "Кошелёк", "cash")
    event(engine, "opening", source, data["source_before"])
    event(engine, "opening", target, data["destination_before"])
    _, before = snapshot(engine)
    posted = event(
        engine, "transfer", source, data["transfer"], target, fee_minor=data["fee"]
    )
    balances, after = snapshot(engine)
    income, expense = statement(engine)
    assert (balances[source], balances[target]) == (
        expected["source_after"],
        expected["destination_after"],
    )
    assert (income, expense) == (expected["income"], expected["expense"])
    assert (
        str(int(after.net_worth_minor) - int(before.net_worth_minor))
        == expected["net_worth_change"]
    )
    assert sum(int(line.amount_minor) for line in posted.lines) == 0


def test_ACC003_credit_is_not_income(engine):
    data, expected = CASES["ACC003"]["input"], CASES["ACC003"]["expected"]
    cash, debt = account(engine, "Банк"), account(engine, "Кредит", "liability")
    event(engine, "opening", cash, data["cash_before"])
    _, before = snapshot(engine)
    event(engine, "loan_draw", cash, data["drawdown"], debt)
    balances, after = snapshot(engine)
    assert (balances[cash], balances[debt]) == (
        expected["cash_after"],
        expected["principal_after"],
    )
    assert statement(engine)[0] == expected["income"]
    assert (
        str(int(after.net_worth_minor) - int(before.net_worth_minor))
        == expected["net_worth_change"]
    )


def test_ACC004_per_currency_balance(engine):
    data, expected = CASES["ACC004"]["input"], CASES["ACC004"]["expected"]
    currencies = {
        row["currency"]: account(engine, row["currency"], currency=row["currency"])
        for row in data["lines"]
    }
    with (
        pytest.raises(ledger.LedgerError, match=expected["reason"]),
        immediate_transaction(engine) as connection,
    ):
        event_id = ledger.create_event_row(
            connection,
            EventInput(
                type="opening",
                account_id=currencies["USD"],
                effective_date=DAY,
                amount_minor="1",
            ),
        )
        ledger.post_lines(
            connection,
            event_id,
            [
                {
                    "account_id": currencies[line["currency"]],
                    "currency_code": line["currency"],
                    "amount_minor": int(line["signed_minor"]),
                    "role": "test",
                }
                for line in data["lines"]
            ],
        )
    with engine.connect() as connection:
        assert (
            len(connection.execute(select(journal_lines)).all())
            == expected["postings_created"]
        )
    assert ledger.event_history(engine) == []


def test_database_guards_block_invalid_and_mutable_postings(engine):
    bank = account(engine, "Банк")
    posted = event(engine, "opening", bank, "100")
    with (
        pytest.raises(IntegrityError, match="unbalanced_currency"),
        immediate_transaction(engine) as connection,
    ):
        draft_id = ledger.create_event_row(
            connection,
            EventInput(
                type="expense",
                account_id=bank,
                effective_date=DAY,
                category_code="food",
                amount_minor="3",
            ),
        )
        connection.execute(
            journal_lines.insert(),
            [
                {
                    "event_id": draft_id,
                    "line_no": 1,
                    "account_id": bank,
                    "currency_code": "USD",
                    "amount_minor": 5,
                    "role": "test",
                },
                {
                    "event_id": draft_id,
                    "line_no": 2,
                    "account_id": bank,
                    "currency_code": "USD",
                    "amount_minor": -3,
                    "role": "test",
                },
            ],
        )
        connection.execute(
            text(
                "UPDATE financial_events SET status='posted', posted_at='now' WHERE id=:id"
            ),
            {"id": draft_id},
        )
    for sql in [
        "UPDATE financial_events SET description='changed' WHERE id=:id",
        "DELETE FROM financial_events WHERE id=:id",
        "UPDATE journal_lines SET amount_minor=1 WHERE event_id=:id",
        "DELETE FROM journal_lines WHERE event_id=:id",
        "INSERT INTO journal_lines (event_id,line_no,account_id,currency_code,amount_minor,role) SELECT event_id,9,account_id,currency_code,1,role FROM journal_lines WHERE event_id=:id AND line_no=1",
        "INSERT OR REPLACE INTO journal_lines SELECT * FROM journal_lines WHERE event_id=:id AND line_no=1",
    ]:
        with (
            pytest.raises(IntegrityError, match="immutable"),
            engine.begin() as connection,
        ):
            connection.execute(text(sql), {"id": posted.id})
    assert snapshot(engine)[0][bank] == "100"


def test_ACC005_refund_reduces_expense_and_cannot_be_doubled(engine):
    data, expected = CASES["ACC005"]["input"], CASES["ACC005"]["expected"]
    cash = account(engine, "Кошелёк", "cash")
    expense = event(
        engine, "expense", cash, data["original_expense"], category_code="food"
    )
    refund = event(engine, "refund", cash, data["refund"], refund_of=expense.id)
    assert statement(engine) == (expected["earned_income"], expected["net_expense"])
    with pytest.raises(ledger.LedgerError, match="refund_exceeds_expense"):
        event(engine, "refund", cash, "61", refund_of=expense.id)
    ledger.reverse(engine, refund.id, "reverse-refund", reason="Проверка исправления")
    assert statement(engine)[1] == data["original_expense"]
    event(engine, "refund", cash, data["original_expense"], refund_of=expense.id)
    assert statement(engine) == ("0", "0")


def test_ACC006_gross_net_payroll(engine):
    data, expected = CASES["ACC006"]["input"], CASES["ACC006"]["expected"]
    cash = account(engine, "Банк")
    event(engine, "salary", cash, data["gross"], tax_minor=data["withheld_tax"])
    balances, summary = snapshot(engine)
    assert balances[cash] == expected["cash_received"]
    assert summary.net_worth_minor == expected["net_worth_change"]
    assert statement(engine) == (expected["income"], expected["tax_expense"])


@pytest.mark.parametrize("case_id", ["DEBT001", "DEBT002"])
def test_debt_payment(engine, case_id):
    data, expected = CASES[case_id]["input"], CASES[case_id]["expected"]
    cash, debt = account(engine, "Банк"), account(engine, "Кредит", "liability")
    event(engine, "opening", cash, "50000")
    event(engine, "opening", debt, data["principal_before"])
    if data["interest_previously_accrued"]:
        event(engine, "interest_accrual", debt, data["interest_paid"])
    before_balances, before = snapshot(engine)
    prior_expense = int(statement(engine)[1])
    event(
        engine,
        "loan_payment",
        cash,
        data["principal_paid"],
        debt,
        interest_minor=data["interest_paid"],
        from_accrual=data["interest_previously_accrued"],
    )
    balances, after = snapshot(engine)
    assert str(int(before_balances[cash]) - int(balances[cash])) == expected["cash_out"]
    assert balances[debt] == expected["principal_after"]
    assert str(int(statement(engine)[1]) - prior_expense) == expected.get(
        "additional_expense", expected.get("expense")
    )
    assert str(
        int(after.net_worth_minor) - int(before.net_worth_minor)
    ) == expected.get("net_worth_change_on_payment", expected.get("net_worth_change"))


@pytest.mark.parametrize("case_id", ["NUM001", "NUM002", "NUM003", "NUM004"])
def test_round_money(case_id):
    case = CASES[case_id]
    value, exponent = case["input"]["value"], case["input"]["currency_exponent"]
    assert round_money(value, exponent)[1] == case["expected"]["value"]


def test_NUM005_rejects_overflow_at_api(client):
    case = CASES["NUM005"]
    cash = client.post(
        f"{BASE}/accounts", headers=headers(), json={"name": "Банк", "kind": "bank"}
    ).json()["id"]
    result = client.post(
        f"{BASE}/events",
        headers=headers(),
        json={
            "type": "opening",
            "effective_date": DAY,
            "account_id": cash,
            "amount_minor": case["input"]["minor_units"],
        },
    )
    assert result.status_code == 422
    assert result.json()["error"] == case["expected"]["reason"]
    assert client.get(f"{BASE}/events").json() == []


def test_NUM006_minor_round_trip_over_js_safe_integer(client):
    case = CASES["NUM006"]
    cash = client.post(
        f"{BASE}/accounts", headers=headers(), json={"name": "Банк", "kind": "bank"}
    ).json()["id"]
    result = client.post(
        f"{BASE}/events",
        headers=headers(),
        json={
            "type": "opening",
            "effective_date": DAY,
            "account_id": cash,
            **case["input"],
        },
    )
    assert result.status_code == 200, result.text
    posted = client.get(f"{BASE}/events/{result.json()['id']}").json()
    assert type(posted["lines"][0]["amount_minor"]) is str
    assert posted["lines"][0]["amount_minor"] == case["expected"]["amount_minor"]
    balances = client.get(f"{BASE}/accounts").json()
    assert balances["accounts"][0]["balance_minor"] == case["expected"]["amount_minor"]


@pytest.mark.parametrize("case_id", ["NW001", "NW002", "NW003"])
def test_net_worth(engine, case_id):
    data, expected = CASES[case_id]["input"], CASES[case_id]["expected"]
    for value in data["assets"]:
        event(engine, "opening", account(engine, "Банк"), value)
    for value in data["liabilities"]:
        event(engine, "opening", account(engine, "Кредит", "liability"), value)
    _, summary = snapshot(engine)
    for field in ("assets", "liabilities", "net_worth"):
        if field in expected:
            assert getattr(summary, f"{field}_minor") == expected[field]
    assert statement(engine) == ("0", "0")


def test_DATE001_uses_half_open_effective_dates(engine):
    data, expected = CASES["DATE001"]["input"], CASES["DATE001"]["expected"]
    cash = account(engine, "Кошелёк", "cash")
    for row in data["events"]:
        event(engine, "other_income", cash, "1", day=row["date"], description=row["id"])
    history = ledger.event_history(
        engine,
        start=date.fromisoformat(data["start"]),
        end_exclusive=date.fromisoformat(data["end_exclusive"]),
    )
    assert [row.description for row in reversed(history)] == expected["included_ids"]


def test_decimal_text_persists_canonical_ascii(engine):
    table = Table(
        "exact_values", MetaData(), Column("value", DecimalText(), nullable=False)
    )
    with engine.begin() as connection:
        table.create(connection)
        connection.execute(
            table.insert(),
            [
                {"value": Decimal("1.2300")},
                {"value": "-0.000"},
                {"value": "0.000000000000000001"},
            ],
        )
        assert connection.execute(
            text("SELECT value, typeof(value) FROM exact_values")
        ).all() == [
            ("1.23", "text"),
            ("0", "text"),
            ("0.000000000000000001", "text"),
        ]
        assert list(connection.scalars(select(table.c.value))) == [
            Decimal("1.23"),
            Decimal(0),
            Decimal("1E-18"),
        ]
        for invalid in (
            0.2,
            "1e-2",
            "NaN",
            ".2",
            "1,2",
            "0.0000000000000000001",
            "9" * 39,
        ):
            with pytest.raises(StatementError) as err:
                connection.execute(table.insert().values(value=invalid))
            assert isinstance(err.value.orig, MoneyError)


def test_aggregation_above_int64_including_one_posting(engine):
    bank, wallet = account(engine, "Банк"), account(engine, "Кошелёк", "cash")
    event(engine, "opening", bank, str(MAX_MINOR))
    event(engine, "salary", bank, str(MAX_MINOR))
    # Two source debits sum to less than SQLite's int64 minimum within this event.
    event(engine, "transfer", bank, str(MAX_MINOR), wallet, fee_minor="1")
    balances, summary = snapshot(engine)
    assert balances[bank] == str(MAX_MINOR - 1)
    assert balances[wallet] == str(MAX_MINOR)
    assert summary.net_worth_minor == str(MAX_MINOR * 2 - 1)


def test_api_mode_account_filters_drafts_archive_and_idempotency(client):
    command = {"name": "Кошелёк", "kind": "cash", "currency_code": "VND"}
    assert client.post(f"{BASE}/accounts", json=command).status_code == 422
    assert (
        client.post(
            f"{BASE}/accounts",
            headers=dict(headers(), **{"X-Capital-Atlas-Data": "real"}),
            json=command,
        ).status_code
        == 422
    )
    account_response = client.post(
        f"{BASE}/accounts", headers=headers("account"), json=command
    )
    assert account_response.status_code == 200, account_response.text
    cash = account_response.json()["id"]
    assert (
        client.post(
            f"{BASE}/accounts", headers=headers("account"), json=command
        ).json()["id"]
        == cash
    )
    assert (
        client.post(
            f"{BASE}/accounts",
            headers=headers("account"),
            json=command | {"name": "Другой"},
        ).status_code
        == 409
    )
    payload = {
        "type": "opening",
        "effective_date": DAY,
        "account_id": cash,
        "amount_minor": "120",
    }
    assert (
        client.post(
            f"{BASE}/events", headers=headers(), json=payload | {"amount_minor": 120}
        ).status_code
        == 422
    )
    draft = client.post(
        f"{BASE}/events?draft=true", headers=headers("open"), json=payload
    ).json()
    assert draft["status"] == "draft" and not draft["lines"]
    assert client.get(f"{BASE}/accounts").json()["accounts"][0]["balance_minor"] == "0"
    assert (
        client.get(
            f"{BASE}/events", params={"account_id": cash, "type": "opening"}
        ).json()[0]["id"]
        == draft["id"]
    )
    path = f"{BASE}/events/{draft['id']}/post"
    first = client.put(path, headers=SYNTHETIC).json()
    assert first["status"] == "posted"
    assert client.put(path, headers=SYNTHETIC).json() == first
    assert (
        client.post(
            f"{BASE}/events?draft=true", headers=headers("open"), json=payload
        ).json()["id"]
        == draft["id"]
    )
    assert (
        client.post(f"{BASE}/events", headers=headers(), json=payload).json()["error"]
        == "opening_exists"
    )
    assert client.put(f"{BASE}/accounts/{cash}/archive", headers=SYNTHETIC).json()[
        "archived_at"
    ]
    assert (
        client.get(f"{BASE}/accounts").json()["accounts"][0]["balance_minor"] == "120"
    )
    assert (
        client.post(f"{BASE}/events", headers=headers(), json=payload).json()["error"]
        == "account_archived"
    )
    assert len(client.get(f"{BASE}/events", params={"account_id": cash}).json()) == 1


def test_concurrent_exactly_once_and_distinct_reversal_keys(engine):
    cash = account(engine, "Банк")
    payload = EventInput(
        type="salary", effective_date=DAY, account_id=cash, amount_minor="99"
    )
    gate = Barrier(5)

    def submit(_):
        gate.wait(timeout=10)
        return ledger.create_event(engine, payload, "same-command", False).id

    with ThreadPoolExecutor(max_workers=5) as pool:
        ids = list(pool.map(submit, range(5)))
    assert len(set(ids)) == 1
    assert snapshot(engine)[0][cash] == "99"
    gate = Barrier(2)

    def reverse(number):
        gate.wait(timeout=10)
        try:
            return ledger.reverse(
                engine, ids[0], f"reverse-{number}", reason="Проверка исправления"
            ).id
        except ledger.LedgerError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reverse, range(2)))
    assert results.count("event_already_reversed") == 1
    assert snapshot(engine)[0][cash] == "0"
    assert len(ledger.event_history(engine)) == 2


def test_interrupted_posting_rolls_back_partial_rows_and_can_be_retried(
    engine, monkeypatch
):
    cash = account(engine, "Банк")
    payload = EventInput(
        type="salary", effective_date=DAY, account_id=cash, amount_minor="99"
    )
    actual_post_lines = ledger.post_lines

    def interrupted(connection, event_id, lines):
        connection.execute(
            insert(journal_lines), dict(lines[0], event_id=event_id, line_no=1)
        )
        raise RuntimeError("synthetic interrupted write")

    with monkeypatch.context() as scoped:
        scoped.setattr(ledger, "post_lines", interrupted)
        with pytest.raises(RuntimeError, match="interrupted write"):
            ledger.create_event(engine, payload, "retry", False)
    assert ledger.event_history(engine) == []
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT count(*) FROM journal_lines")).scalar_one()
            == 0
        )
        assert (
            connection.execute(text("SELECT count(*) FROM accounts")).scalar_one() == 1
        )
    assert ledger.post_lines is actual_post_lines
    assert ledger.create_event(engine, payload, "retry", False).status == "posted"
    assert snapshot(engine)[0][cash] == "99"


def test_correction_atomicity_reversal_links_and_history(engine):
    cash, debt = account(engine, "Банк"), account(engine, "Долг", "liability")
    draw = event(engine, "loan_draw", cash, "100", debt)
    event(engine, "loan_payment", cash, "80", debt, day="2025-01-02")
    with pytest.raises(ledger.LedgerError, match="invalid_debt_history"):
        ledger.reverse(engine, draw.id, "invalid", reason="Проверка исправления")
    replacement = EventInput.model_validate(
        draw.command.model_dump() | {"amount_minor": "50"}
    )
    with pytest.raises(ledger.LedgerError, match="invalid_debt_history"):
        ledger.correct(
            engine, draw.id, replacement, "correct", reason="Проверка исправления"
        )
    assert ledger.read_event(engine, draw.id).reversed_by is None
    assert snapshot(engine)[0] == {cash: "20", debt: "20"}
    replacement = replacement.model_copy(update={"amount_minor": "90"})
    result = ledger.correct(
        engine, draw.id, replacement, "correct", reason="Проверка исправления"
    )
    assert (
        result["reversal"].reversal_of == draw.id
        and result["replacement"].replacement_of == draw.id
    )
    assert (
        ledger.correct(
            engine, draw.id, replacement, "correct", reason="Проверка исправления"
        )
        == result
    )
    assert snapshot(engine)[0] == {cash: "10", debt: "10"}


def test_migration_of_versioned_settings_is_transactional(tmp_path, monkeypatch):
    from alembic import command, op
    from alembic.config import Config as AlembicConfig

    engine = make_engine(Config(data_dir=tmp_path))
    try:
        config = AlembicConfig(str(ROOT / "backend/alembic.ini"))
        with immediate_transaction(engine) as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0001_preferences")
            connection.execute(
                text("UPDATE preferences SET theme='light', sidebar_collapsed=1")
            )
        with monkeypatch.context() as scoped:

            def fail(*_args, **_kwargs):
                raise RuntimeError("interrupted new migration")

            scoped.setattr(op, "bulk_insert", fail)
            with pytest.raises(RuntimeError, match="interrupted new migration"):
                migrate(engine)
        assert inspect(engine).get_table_names() == ["alembic_version", "preferences"]
        migrate(engine)
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT theme, sidebar_collapsed FROM preferences")
            ).one() == ("light", 1)
            assert (
                connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one()
                == "0006_fx_provider_snapshots"
            )
            assert connection.execute(text("PRAGMA foreign_key_check")).first() is None
    finally:
        engine.dispose()


def test_currency_isolation_and_overdraft(engine):
    usd, eur = account(engine, "USD"), account(engine, "EUR", currency="EUR")
    event(engine, "opening", usd, "-100")
    event(engine, "opening", eur, "200")
    with pytest.raises(ledger.LedgerError, match="currency_mismatch"):
        event(engine, "transfer", eur, "100", usd)
    totals = {
        row.currency_code: row
        for row in ledger.account_snapshot(engine, date.today()).balances
    }
    assert (totals["USD"].assets_minor, totals["USD"].liabilities_minor) == ("0", "100")
    assert (totals["EUR"].assets_minor, totals["EUR"].liabilities_minor) == ("200", "0")


def test_history_matches_related_accounts_without_lines_and_their_reversals(engine):
    cash, debt = account(engine, "Банк"), account(engine, "Долг", "liability")
    interest = event(engine, "interest_payment", cash, "50", debt)
    assert {line.account_id for line in interest.lines}.isdisjoint({debt})
    reversal = ledger.reverse(
        engine, interest.id, "reverse-interest", reason="Проверка исправления"
    )
    assert [row.id for row in ledger.event_history(engine, account_id=debt)] == [
        reversal.id,
        interest.id,
    ]

    withheld = event(engine, "salary", cash, "500", tax_minor="500")
    assert {line.account_id for line in withheld.lines}.isdisjoint({cash})
    assert [
        row.id for row in ledger.event_history(engine, account_id=cash, kind="salary")
    ] == [withheld.id]
