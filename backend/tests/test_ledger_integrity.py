from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from backend.api.ledger_schemas import EventInput
from backend.config import Config
from backend.main import create_app
from backend.services import ledger
from backend.services.money import MAX_MINOR
from backend.storage.ledger import journal_lines
from backend.tests import test_ledger as shared_ledger
from backend.tests.test_ledger import (
    BASE,
    DAY,
    SYNTHETIC,
    account,
    event,
    headers,
    snapshot,
)

client = shared_ledger.client
engine = shared_ledger.engine
REASON = "Исправлена сумма"


def post(client, account_id, kind, amount, **values):
    response = client.post(
        f"{BASE}/events",
        headers=headers(),
        json={
            "type": kind,
            "effective_date": DAY,
            "account_id": account_id,
            "amount_minor": amount,
        }
        | values,
    )
    assert response.is_success, response.text
    return response.json()


def bank(client, name, currency="USD"):
    response = client.post(
        f"{BASE}/accounts",
        headers=headers(),
        json={"name": name, "kind": "bank", "currency_code": currency},
    )
    assert response.is_success, response.text
    return response.json()["id"]


def test_archived_expense_preserves_both_account_balances_after_restart(tmp_path):
    app = create_app(Config(data_dir=tmp_path), frontend_dir=tmp_path)
    with TestClient(app, base_url="http://localhost") as http:
        source, wallet = bank(http, "Банк"), bank(http, "Кошелёк")
        post(http, source, "opening", "100000")
        post(http, wallet, "opening", "30000")
        original = post(http, source, "expense", "14975", category_code="food")
        assert http.put(
            f"{BASE}/accounts/{source}/archive", headers=SYNTHETIC
        ).is_success
        command = original["command"] | {
            "amount_minor": "14875",
            "correction_reason": REASON,
        }
        path = f"{BASE}/events/{original['id']}/correction"
        denied = http.post(
            path, headers=headers("wrong"), json=command | {"account_id": wallet}
        )
        assert denied.status_code == 409
        assert denied.json()["error"] == "correction_account_change_unconfirmed"
        assert http.get(f"{BASE}/events/{original['id']}").json()["reversed_by"] is None
        response = http.post(path, headers=headers("same-bank"), json=command)
        assert response.is_success, response.text
        corrected = response.json()
        assert (
            http.post(path, headers=headers("same-bank"), json=command).json()
            == corrected
        )
        assert corrected["reversal"]["correction_reason"] == REASON
        assert corrected["replacement"]["correction_reason"] == REASON
        assert {
            line["account_id"]: line["amount_minor"]
            for line in corrected["replacement"]["lines"]
        } == {source: "-14875", "USD:food": "14875"}
        assert {line["account_id"] for line in corrected["reversal"]["lines"]} == {
            source,
            "USD:food",
        }
        history = http.get(f"{BASE}/events").json()
        assert len(history) == 5

    with TestClient(app, base_url="http://localhost") as http:
        assert http.get(f"{BASE}/events").json() == history
        assert {
            row["id"]: row["balance_minor"]
            for row in http.get(f"{BASE}/accounts").json()["accounts"]
        } == {source: "85125", wallet: "30000"}
        with app.state.engine.connect() as connection:
            assert connection.execute(text("PRAGMA integrity_check")).all() == [("ok",)]
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
            totals = dict(
                connection.execute(
                    select(journal_lines.c.account_id, text("SUM(amount_minor)"))
                    .where(journal_lines.c.account_id.in_((source, wallet)))
                    .group_by(journal_lines.c.account_id)
                ).all()
            )
        assert totals == {source: 85125, wallet: 30000}


def test_archived_transfer_fee_links_and_backdated_replacement_stay_exact(engine):
    source, wallet = account(engine, "Банк"), account(engine, "Кошелёк", "cash")
    event(engine, "opening", source, "100000")
    event(engine, "opening", wallet, "30000")
    original = event(engine, "transfer", source, "10000", wallet, fee_minor="200")
    assert snapshot(engine)[0] == {source: "89800", wallet: "40000"}
    for account_id in (source, wallet):
        ledger.archive_account(engine, account_id)
    payload = original.command.model_copy(
        update={
            "amount_minor": "10450",
            "fee_minor": "325",
            "effective_date": date(2025, 1, 2),
        }
    )
    with pytest.raises(ledger.LedgerError, match="account_archived"):
        event(engine, "transfer", source, "10450", wallet, fee_minor="325")

    def replace(index):
        try:
            return ledger.correct(
                engine, original.id, payload, f"correct-{index}", reason=REASON
            )
        except ledger.LedgerError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(replace, range(2)))
    assert outcomes.count("event_already_replaced") == 1
    result = next(item for item in outcomes if isinstance(item, dict))
    old_day = ledger.account_snapshot(engine, date(2025, 1, 1))
    assert {item.id: item.balance_minor for item in old_day.accounts} == {
        source: "100000",
        wallet: "30000",
    }
    balances, total = snapshot(engine)
    assert balances == {source: "89225", wallet: "40450"}
    assert total.assets_minor == total.net_worth_minor == "129675"
    assert result["reversal"].effective_date == date(2025, 1, 1)
    assert result["replacement"].effective_date == date(2025, 1, 2)
    assert (
        result["replacement"].replacement_of
        == result["reversal"].reversal_of
        == original.id
    )
    assert {line.account_id for line in result["replacement"].lines} == {
        source,
        wallet,
        "USD:fees",
    }
    assert (
        sum(
            int(line.amount_minor)
            for line in result["replacement"].lines
            if line.account_id == source
        )
        == -10775
    )
    assert (
        next(
            line.amount_minor
            for line in result["replacement"].lines
            if line.account_id == wallet
        )
        == "10450"
    )
    assert (
        next(
            line.amount_minor
            for line in result["replacement"].lines
            if line.account_id == "USD:fees"
        )
        == "325"
    )


@pytest.mark.parametrize(
    ("kind", "amount", "revised", "primary", "related", "extra", "expected"),
    [
        ("opening", "10000", "12000", "bank", None, {}, ("12000", "0")),
        ("salary", "5000", "5500", "bank", None, {"tax_minor": "500"}, ("5000", "0")),
        ("other_income", "4000", "3500", "bank", None, {}, ("3500", "0")),
        ("loan_draw", "10000", "8000", "bank", "loan", {}, ("8000", "8000")),
        ("loan_payment", "1000", "1250", "bank", "loan", {}, ("8750", "8750")),
        ("interest_payment", "100", "120", "bank", "loan", {}, ("-120", "0")),
        ("interest_accrual", "100", "120", "loan", None, {}, ("0", "120")),
        ("refund", "100", "125", "bank", None, {}, ("-75", "0")),
    ],
)
def test_historical_corrections_keep_the_original_account_roles(
    engine,
    kind,
    amount,
    revised,
    primary,
    related,
    extra,
    expected,
):
    ids = {
        "bank": account(engine, "Банк"),
        "loan": account(engine, "Долг", "liability"),
    }
    if kind == "loan_payment":
        event(engine, "loan_draw", ids["bank"], "10000", ids["loan"])
    if kind == "refund":
        expense = event(engine, "expense", ids["bank"], "200", category_code="food")
        extra = {"refund_of": expense.id}
    origin = event(engine, kind, ids[primary], amount, ids.get(related), **extra)
    for account_id in ids.values():
        ledger.archive_account(engine, account_id)
    result = ledger.correct(
        engine,
        origin.id,
        origin.command.model_copy(update={"amount_minor": revised}),
        "new",
        reason=REASON,
    )
    assert result["replacement"].command.account_id == ids[primary]
    assert result["replacement"].command.related_account_id == ids.get(related)
    balances, _ = snapshot(engine)
    assert (balances[ids["bank"]], balances[ids["loan"]]) == expected


def test_account_move_requires_explicit_confirmation_and_preserves_currency(client):
    source = bank(client, "Банк")
    target = bank(client, "Другой банк")
    euro = bank(client, "Евро", "EUR")
    original = post(client, source, "expense", "100", category_code="food")
    path = f"{BASE}/events/{original['id']}/correction"
    body = original["command"] | {"account_id": target}
    for no_reason in (body, body | {"correction_reason": "   "}):
        assert client.post(path, headers=headers(), json=no_reason).status_code == 422
    assert (
        client.post(
            path, headers=headers(), json=body | {"correction_reason": REASON}
        ).json()["error"]
        == "correction_account_change_unconfirmed"
    )
    corrected = body | {"correction_reason": REASON, "confirm_account_change": True}
    assert (
        client.post(
            path, headers=headers(), json=corrected | {"account_id": euro}
        ).json()["error"]
        == "correction_currency_change"
    )
    assert client.get(f"{BASE}/events/{original['id']}").json()["reversed_by"] is None
    assert (
        client.post(path, headers=headers(), json=corrected).json()["replacement"][
            "command"
        ]["account_id"]
        == target
    )


def test_reversal_requires_reason_and_existing_reversal_is_reused(client):
    original = post(
        client, bank(client, "Банк"), "expense", "100", category_code="food"
    )
    path = f"{BASE}/events/{original['id']}"
    assert client.post(path + "/reversal", headers=headers()).status_code == 422
    assert (
        client.post(
            path + "/reversal", headers=headers(), json={"correction_reason": " "}
        ).status_code
        == 422
    )
    reversal = client.post(
        path + "/reversal",
        headers=headers("reverse"),
        json={"correction_reason": REASON},
    ).json()
    assert reversal["correction_reason"] == REASON
    assert (
        client.post(
            path + "/reversal",
            headers=headers("reverse"),
            json={"correction_reason": REASON},
        ).json()
        == reversal
    )
    correction = original["command"] | {
        "amount_minor": "90",
        "correction_reason": "Уточнена запись",
    }
    result = client.post(
        path + "/correction", headers=headers(), json=correction
    ).json()
    assert result["reversal"] == reversal
    assert result["replacement"]["correction_reason"] == "Уточнена запись"


def test_salary_net_is_distinguished_from_explicit_gross(client):
    source = bank(client, "Банк")
    net = post(client, source, "salary", "450000")
    gross = post(
        client, source, "salary", "500000", salary_basis="gross", tax_minor="50000"
    )
    assert net["salary_basis"] == net["command"]["salary_basis"] == "net_only"
    assert net["command"]["tax_minor"] is None
    assert gross["salary_basis"] == "gross"
    assert [line["amount_minor"] for line in net["lines"]] == ["450000", "-450000"]
    assert [line["amount_minor"] for line in gross["lines"]] == [
        "450000",
        "-500000",
        "50000",
    ]
    command = net["command"]
    assert (
        client.post(
            f"{BASE}/events",
            headers=headers(),
            json=command | {"salary_basis": "gross"},
        ).json()["error"]
        == "gross_salary_tax_required"
    )
    assert (
        client.post(
            f"{BASE}/events", headers=headers(), json=command | {"tax_minor": "0"}
        ).json()["error"]
        == "net_salary_with_tax"
    )
    assert [row["salary_basis"] for row in client.get(f"{BASE}/events").json()] == [
        "gross",
        "net_only",
    ]


def test_missing_opening_balance_is_distinct_from_confirmed_zero(client):
    source = bank(client, "Банк")
    before = client.get(f"{BASE}/accounts", params={"as_of": DAY}).json()
    assert before["accounts"][0]["balance_minor"] == "0"
    assert before["accounts"][0]["opening_status"] == "unknown"
    assert before["balances"][0]["opening_balances_complete"] is False
    command = {"effective_date": DAY}
    path = f"{BASE}/accounts/{source}/opening-zero"
    assert (
        client.put(path, headers=SYNTHETIC, json=command).json()["opening_status"]
        == "confirmed_zero"
    )
    assert client.put(path, headers=SYNTHETIC, json=command).is_success
    assert client.get(f"{BASE}/events").json() == []
    assert (
        client.get(f"{BASE}/accounts", params={"as_of": "2024-12-31"}).json()[
            "accounts"
        ][0]["opening_status"]
        == "unknown"
    )
    assert (
        client.get(f"{BASE}/accounts", params={"as_of": DAY}).json()["balances"][0][
            "opening_balances_complete"
        ]
        is True
    )
    wrong = client.post(
        f"{BASE}/events",
        headers=headers(),
        json={
            "type": "opening",
            "effective_date": "2025-01-02",
            "account_id": source,
            "amount_minor": "150",
        },
    )
    assert wrong.json()["error"] == "opening_zero_date_mismatch"
    post(client, source, "opening", "150")
    end = client.get(f"{BASE}/accounts", params={"as_of": DAY}).json()
    assert end["accounts"][0]["opening_status"] == "posted"
    assert end["accounts"][0]["balance_minor"] == "150"


def test_future_date_is_draft_only_and_does_not_affect_balances(client):
    source = bank(client, "Банк")
    future = (date.today() + timedelta(days=2)).isoformat()
    command = {
        "type": "other_income",
        "effective_date": future,
        "account_id": source,
        "amount_minor": "100",
    }
    response = client.post(f"{BASE}/events", headers=headers("planned"), json=command)
    assert response.status_code == 422
    assert response.json()["error"] == "future_effective_date"
    assert client.get(f"{BASE}/events").json() == []
    draft = client.post(
        f"{BASE}/events?draft=true", headers=headers(), json=command
    ).json()
    assert draft["status"] == "draft" and not draft["lines"]
    assert (
        client.put(f"{BASE}/events/{draft['id']}/post", headers=SYNTHETIC).json()[
            "error"
        ]
        == "future_effective_date"
    )
    assert (
        client.get(f"{BASE}/accounts", params={"as_of": future}).json()["accounts"][0][
            "balance_minor"
        ]
        == "0"
    )
    original = post(client, source, "other_income", "99")
    response = client.post(
        f"{BASE}/events/{original['id']}/correction",
        headers=headers(),
        json=command | {"correction_reason": REASON},
    )
    assert response.json()["error"] == "future_effective_date"
    assert client.get(f"{BASE}/events/{original['id']}").json()["reversed_by"] is None


def test_ledger_validation_and_errors_send_no_store(client):
    oversize = MAX_MINOR + 1
    for path, status in (
        ("/reference", 200),
        ("/events/1", 404),
        (f"/events/{oversize}", 422),
        (f"/events?offset={oversize}", 422),
    ):
        response = client.get(BASE + path)
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "no-store"
    assert "no-store" not in client.get("/api/v1/dashboard").headers.get(
        "Cache-Control", ""
    )


def test_upgrade_populated_0002_keeps_history_and_rolls_back_added_columns(
    tmp_path, monkeypatch
):
    from alembic import command, op
    from alembic.config import Config as AlembicConfig

    from backend.config import ROOT
    from backend.storage.database import immediate_transaction, make_engine, migrate

    config = Config(data_dir=tmp_path)
    db = make_engine(config)
    account_id = "a" * 32
    try:
        alembic = AlembicConfig(str(ROOT / "backend/alembic.ini"))
        with immediate_transaction(db) as connection:
            alembic.attributes["connection"] = connection
            command.upgrade(alembic, "0002_ledger")
            connection.exec_driver_sql("UPDATE preferences SET theme='light'")
            connection.execute(
                text("""
                INSERT INTO accounts (id, name, kind, currency_code, system_code, created_at)
                VALUES (:id, 'Банк', 'bank', 'USD', NULL, :day),
                       ('USD:salary', 'Зарплата', 'income', 'USD', 'salary', :day)
            """),
                {"id": account_id, "day": DAY},
            )
            payload = EventInput(
                type="salary",
                account_id=account_id,
                effective_date=DAY,
                amount_minor="450",
            )
            connection.execute(
                text("""
                INSERT INTO financial_events (id, type, status, effective_date, recorded_at, command)
                VALUES (1, 'salary', 'draft', :day, :day, :command)
            """),
                {"day": DAY, "command": payload.model_dump_json(exclude_none=True)},
            )
            connection.execute(
                text("""
                INSERT INTO journal_lines (event_id, line_no, account_id, currency_code, amount_minor, role, category_code)
                VALUES (1, 1, :id, 'USD', 450, 'operating_income', NULL),
                       (1, 2, 'USD:salary', 'USD', -450, 'operating_income', 'salary')
            """),
                {"id": account_id},
            )
            connection.execute(
                text("""
                UPDATE financial_events SET status='posted', posted_at=:day WHERE id=1
            """),
                {"day": DAY},
            )

        add_column = op.add_column
        with monkeypatch.context() as scoped:

            def interrupt(table, column):
                if table == "financial_events":
                    raise RuntimeError("interrupted integrity migration")
                add_column(table, column)

            scoped.setattr(op, "add_column", interrupt)
            with pytest.raises(RuntimeError, match="interrupted integrity migration"):
                migrate(db)
        with db.connect() as connection:
            assert "opening_zero_confirmed_on" not in {
                row.name
                for row in connection.execute(text("PRAGMA table_info(accounts)"))
            }
            assert (
                connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one()
                == "0002_ledger"
            )
            assert (
                connection.execute(
                    text("SELECT count(*) FROM journal_lines")
                ).scalar_one()
                == 2
            )
        migrate(db)
        migrate(db)
        stored = ledger.read_event(db, 1)
        assert [line.amount_minor for line in stored.lines] == ["450", "-450"]
        assert stored.salary_basis is stored.correction_reason is None
        accounts, _ = snapshot(db)
        assert accounts[account_id] == "450"
        with db.connect() as connection:
            assert (
                connection.execute(text("SELECT theme FROM preferences")).scalar_one()
                == "light"
            )
            assert connection.execute(text("PRAGMA integrity_check")).all() == [("ok",)]
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    finally:
        db.dispose()


def test_archived_account_analytics_follow_reversal_and_replacement_dates(client):
    source = bank(client, "Архивируемый банк")
    wallet = bank(client, "Контрольный кошелёк")
    euro = bank(client, "Счёт EUR", "EUR")
    loan_response = client.post(
        f"{BASE}/accounts",
        headers=headers(),
        json={"name": "Архивируемый заём", "kind": "liability", "currency_code": "USD"},
    )
    assert loan_response.is_success, loan_response.text
    loan = loan_response.json()["id"]

    opening = post(client, source, "opening", "100000")
    post(client, wallet, "opening", "30000")
    post(client, loan, "opening", "20000")
    post(client, euro, "opening", "5000")
    original = post(
        client,
        source,
        "expense",
        "14975",
        effective_date="2025-01-10",
        category_code="food",
    )
    original_path = f"{BASE}/events/{original['id']}"
    replacement_payload = original["command"] | {
        "amount_minor": "14875",
        "effective_date": "2025-01-11",
        "correction_reason": REASON,
    }

    def assert_balances(as_of, source_balance, usd_assets, usd_capital):
        response = client.get(f"{BASE}/accounts", params={"as_of": as_of})
        assert response.is_success, response.text
        snapshot = response.json()
        assert snapshot["as_of"] == as_of
        assert {row["id"]: row["balance_minor"] for row in snapshot["accounts"]} == {
            source: source_balance,
            wallet: "30000",
            loan: "20000",
            euro: "5000",
        }
        assert {row["currency_code"]: row for row in snapshot["balances"]} == {
            "EUR": {
                "currency_code": "EUR",
                "assets_minor": "5000",
                "liabilities_minor": "0",
                "net_worth_minor": "5000",
                "opening_balances_complete": True,
            },
            "USD": {
                "currency_code": "USD",
                "assets_minor": usd_assets,
                "liabilities_minor": "20000",
                "net_worth_minor": usd_capital,
                "opening_balances_complete": True,
            },
        }
        return {row["id"]: row["archived_at"] for row in snapshot["accounts"]}

    assert_balances("2025-01-09", "100000", "130000", "110000")
    assert_balances("2025-01-10", "85025", "115025", "95025")
    for account_id in (source, loan):
        response = client.put(
            f"{BASE}/accounts/{account_id}/archive", headers=SYNTHETIC
        )
        assert response.is_success, response.text
    archived = assert_balances("2025-01-10", "85025", "115025", "95025")
    assert archived[source] and archived[loan]
    assert archived[wallet] is None and archived[euro] is None

    rejected = client.post(
        f"{original_path}/correction",
        headers=headers(),
        json=replacement_payload | {"account_id": wallet},
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"] == "correction_account_change_unconfirmed"
    assert client.get(original_path).json()["reversed_by"] is None
    assert_balances("2025-01-11", "85025", "115025", "95025")

    response = client.post(
        f"{original_path}/reversal",
        headers=headers(),
        json={"correction_reason": REASON},
    )
    assert response.is_success, response.text
    reversal = response.json()
    assert reversal["effective_date"] == "2025-01-10"
    assert_balances("2025-01-10", "100000", "130000", "110000")
    assert_balances("2025-01-11", "100000", "130000", "110000")

    response = client.post(
        f"{original_path}/correction",
        headers=headers(),
        json=replacement_payload,
    )
    assert response.is_success, response.text
    result = response.json()
    replacement = result["replacement"]
    assert result["reversal"]["id"] == reversal["id"]
    assert replacement["replacement_of"] == original["id"]
    assert replacement["effective_date"] == "2025-01-11"
    assert replacement["command"]["account_id"] == source
    assert_balances("2025-01-10", "100000", "130000", "110000")
    assert_balances("2025-01-11", "85125", "115125", "95125")

    response = client.get(f"{BASE}/events", params={"account_id": source})
    assert response.is_success, response.text
    assert [row["id"] for row in response.json()] == [
        replacement["id"],
        reversal["id"],
        original["id"],
        opening["id"],
    ]
