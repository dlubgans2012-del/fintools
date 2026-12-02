"""Independent journal-to-report oracles for the 03.2 integration."""

import json
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.config import Config
from backend.main import create_app

ANALYTICS = "/api/v1/analytics"
LEDGER = "/api/v1/ledger"
SYNTHETIC = {"X-Capital-Atlas-Data": "synthetic"}
JAN = {"period": "custom", "start": "2025-01-01", "end": "2025-01-31"}


def headers():
    return SYNTHETIC | {"Idempotency-Key": uuid4().hex}


@pytest.fixture
def book(tmp_path):
    with TestClient(
        create_app(Config(data_dir=tmp_path)), base_url="http://localhost"
    ) as client:
        yield client


def result(response):
    assert response.is_success, response.text
    return response.json()


def account(book, name, currency="USD", kind="bank"):
    return result(
        book.post(
            LEDGER + "/accounts",
            headers=headers(),
            json={"name": name, "currency_code": currency, "kind": kind},
        )
    )["id"]


def post(book, kind, account_id, amount, day="2025-01-02", **fields):
    return result(
        book.post(
            LEDGER + "/events",
            headers=headers(),
            json={
                "type": kind,
                "account_id": account_id,
                "amount_minor": str(amount),
                "effective_date": day,
                **fields,
            },
        )
    )


def report(book, **params):
    return result(book.get(ANALYTICS + "/dashboard", params=JAN | params))


def metric(report, name):
    return report["metrics"][name]["value"]


def test_salary_category_cannot_change_its_economic_source(book):
    checking = account(book, "Зарплатный")
    response = book.post(
        LEDGER + "/events",
        headers=headers(),
        json={
            "type": "salary",
            "effective_date": "2025-01-02",
            "account_id": checking,
            "amount_minor": "62000",
            "category_code": "dividends",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"] == "salary_category_not_active"


def test_an_external_fee_belongs_to_the_account_that_paid_it(book):
    checking, pocket = account(book, "Основной"), account(book, "Получатель")
    post(book, "opening", checking, 10000, "2024-12-31")
    post(book, "opening", pocket, 1000, "2024-12-31")
    post(book, "transfer", checking, 1000, related_account_id=pocket, fee_minor="75")
    origin = report(book, account=checking, basis="cash_received")
    destination = report(book, account=pocket, basis="cash_received")
    assert [metric(origin, key) for key in ("expense", "fees", "cash_flow")] == [
        "75",
        "75",
        "-75",
    ]
    assert [metric(destination, key) for key in ("expense", "fees", "cash_flow")] == [
        "0",
        "0",
        "0",
    ]
    assert (
        result(
            book.get(ANALYTICS + "/details/expense", params=JAN | {"account": pocket})
        )["items"]
        == []
    )
    assert {row["id"]: row["balance_minor"] for row in report(book)["accounts"]} == {
        checking: "8925",
        pocket: "2000",
    }


def test_report_distinguishes_an_unavailable_scope_from_zero_activity(book):
    checking = account(book, "USD")
    post(book, "opening", checking, 10000, "2025-01-01")
    for scope in ({"currency": "VND"}, {"start": "2024-12-01", "end": "2024-12-31"}):
        view = report(book, **scope)
        assert view["metrics"]["income"]["status"] == "empty"
        assert metric(view, "income") is None
        assert all(
            point["values"]["cash_flow"]["value"] is None for point in view["monthly"]
        )
    assert metric(report(book), "income") == "0"
    assert metric(report(book), "expense") == "0"


def test_explicit_legacy_withholding_proves_gross_income(book):
    checking = account(book, "Банк")
    recorded = post(book, "salary", checking, 50000, tax_minor="5000")
    # This is the command that a pre-normalization ledger wrote. Recreate
    # the same posted record through the SQLite insertion/posting guards.
    with book.app.state.engine.begin() as connection:
        timestamp = "2025-01-02T08:00:00+00:00"
        command = json.dumps(
            {
                "type": "salary",
                "account_id": checking,
                "effective_date": "2025-01-02",
                "amount_minor": "50000",
                "tax_minor": "5000",
            }
        )
        old_id = connection.exec_driver_sql(
            "INSERT INTO financial_events(type,status,effective_date,recorded_at,command) "
            "VALUES ('salary','draft','2025-01-02',?,?)",
            (timestamp, command),
        ).lastrowid
        connection.exec_driver_sql(
            "INSERT INTO journal_lines (event_id,line_no,account_id,currency_code,amount_minor,role,category_code) "
            "SELECT ?,line_no,account_id,currency_code,amount_minor,role,category_code FROM journal_lines WHERE event_id=?",
            (old_id, recorded["id"]),
        )
        connection.exec_driver_sql(
            "UPDATE financial_events SET status='posted', posted_at=? WHERE id=?",
            (timestamp, old_id),
        )
    view = report(book)
    assert [
        metric(view, name)
        for name in ("income", "active_income", "expense", "disposable_income")
    ] == [
        "100000",
        "100000",
        "10000",
        "90000",
    ]
    details = result(book.get(ANALYTICS + "/details/income", params=JAN))
    assert sum(int(item["contribution_minor"]) for item in details["items"]) == 100000


def test_independent_leap_month_reconciliation_with_archived_replacement(
    book, monkeypatch
):
    from backend.services import budget

    class ReportDate(date):
        @classmethod
        def today(cls):
            return cls(2024, 2, 29)

    monkeypatch.setattr(budget, "date", ReportDate)
    bank, wallet = account(book, "Банк"), account(book, "Кошелёк", kind="cash")
    loan = account(book, "Долг", kind="liability")
    for identifier, amount in ((bank, 200000), (wallet, 50000), (loan, 30000)):
        post(book, "opening", identifier, amount, "2024-01-31")
    post(
        book,
        "salary",
        bank,
        124000,
        "2024-02-01",
        salary_basis="gross",
        tax_minor="4000",
    )
    food = post(book, "expense", bank, 21300, "2024-02-02", category_code="food")
    change = post(book, "expense", bank, 2700, "2024-02-29", category_code="health")
    post(
        book,
        "transfer",
        bank,
        10000,
        "2024-02-03",
        related_account_id=wallet,
        fee_minor="125",
    )
    post(book, "loan_draw", bank, 45000, "2024-02-04", related_account_id=loan)
    post(book, "interest_accrual", loan, 630, "2024-02-06")
    post(
        book,
        "loan_payment",
        bank,
        9000,
        "2024-02-07",
        related_account_id=loan,
        interest_minor="475",
        from_accrual=True,
    )
    for code, identifier, gross, tax in (
        ("bank_interest", bank, 1100, "100"),
        ("dividends", wallet, 2250, "250"),
        ("coupons", bank, 3000, "0"),
        ("rent", bank, 4000, "0"),
        ("other_passive", bank, 5000, "0"),
    ):
        post(
            book,
            "other_income",
            identifier,
            gross,
            "2024-02-29",
            category_code=code,
            tax_minor=tax,
            salary_basis="gross",
        )
    plan = result(
        book.put(
            ANALYTICS + "/budgets/2024-02/USD",
            headers=SYNTHETIC,
            json={
                "total_minor": "26000",
                "lines": [{"category_code": "food", "amount_minor": "22000"}],
            },
        )
    )
    assert plan["total"]["actual_minor"] == "24600"
    assert plan["total"]["remaining_minor"] == "1400"
    feb = {"start": "2024-02-01", "end": "2024-02-29"}
    cash = report(book, **feb, basis="cash_received")
    expected = {
        "assets": "396400",
        "liabilities": "66155",
        "net_worth": "330245",
        "net_worth_change": "110245",
        "liabilities_change": "36155",
        "income": "135000",
        "active_income": "120000",
        "expense": "24600",
        "passive_received": "15000",
        "passive_share": "0.111111111111",
        "passive_coverage": "0.609756097561",
        "cfo": "110400",
        "cff": "36000",
        "cash_flow": "146400",
        "savings_rate": "0.817777777778",
        "interest_paid": "475",
        "principal_paid": "9000",
        "fees": "125",
    }
    assert {key: metric(cash, key) for key in expected} == expected
    assert cash["metrics"]["passive_coverage"]["status"] == "provisional"
    assert {row["code"]: row["amount_minor"] for row in cash["passive_sources"]} == {
        "bank_interest": "1000",
        "dividends": "2000",
        "coupons": "3000",
        "rent": "4000",
        "other_passive": "5000",
    }
    for key in (
        "free_cash_flow",
        "liquid_net_worth",
        "liquid_asset_ratio",
        "debt_to_income",
    ):
        assert cash["metrics"][key]["value"] is None and cash["metrics"][key]["reason"]
    accrual = report(book, **feb)
    assert [metric(accrual, key) for key in ("income", "expense", "passive")] == [
        "139350",
        "29105",
        "15350",
    ]

    result(book.put(LEDGER + f"/accounts/{bank}/archive", headers=SYNTHETIC))
    correction = change["command"] | {
        "effective_date": "2024-03-01",
        "amount_minor": "3300",
        "category_code": "food",
        "correction_reason": "Сверка периода",
    }
    blocked = book.post(
        LEDGER + f"/events/{change['id']}/correction",
        headers=headers(),
        json=correction | {"account_id": wallet},
    )
    assert (
        blocked.status_code == 409
        and blocked.json()["error"] == "correction_account_change_unconfirmed"
    )
    replacement = result(
        book.post(
            LEDGER + f"/events/{change['id']}/correction",
            headers=headers(),
            json=correction,
        )
    )
    assert replacement["replacement"]["command"]["account_id"] == bank
    post(book, "refund", wallet, 3500, "2024-03-02", refund_of=food["id"])

    assert (
        result(book.get(ANALYTICS + "/budgets/2024-02/USD"))["total"]["actual_minor"]
        == "21900"
    )
    historic = report(book, start="2024-02-01", end="2024-03-31", basis="cash_received")
    assert [p["values"]["net_worth"]["value"] for p in historic["monthly"]] == [
        "332945",
        "333145",
    ]
    assert [p["values"]["expense"]["value"] for p in historic["monthly"]] == [
        "21900",
        "-200",
    ]
    assert {row["id"]: row["balance_minor"] for row in historic["accounts"]} == {
        bank: "333800",
        wallet: "65500",
        loan: "66155",
    }
    march = {"start": "2024-03-01", "end": "2024-03-31"}
    detail = result(
        book.get(
            ANALYTICS + "/details/expense", params=JAN | march | {"category": "food"}
        )
    )
    assert sorted(int(row["contribution_minor"]) for row in detail["items"]) == [
        -3500,
        3300,
    ]
    with book.app.state.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        signed = dict(
            connection.exec_driver_sql(
                "SELECT account_id, SUM(amount_minor) FROM journal_lines WHERE account_id IN (?,?) GROUP BY account_id",
                (bank, wallet),
            ).all()
        )
        assert signed == {bank: 333800, wallet: 65500}


def test_all_reference_currencies_keep_minor_units_and_dates_isolated(book):
    amounts = {
        "USD": ("2024-08-01", "20301"),
        "EUR": ("2024-09-01", "20601"),
        "RUB": ("2024-10-01", "90051"),
        "UZS": ("2024-11-01", "9007199254740993"),
        "THB": ("2024-12-01", "7923"),
        "VND": ("2025-01-01", "9007199254740995"),
    }
    for code, (day, value) in amounts.items():
        identifier = account(book, code, currency=code)
        post(book, "opening", identifier, value, day)
    for code, (day, value) in amounts.items():
        view = result(
            book.get(
                ANALYTICS + "/dashboard", params={"period": "all", "currency": code}
            )
        )
        assert view["mixed_currencies"]
        assert view["window"]["start"] == day
        assert metric(view, "assets") == value


@pytest.mark.parametrize(
    ("plan", "actual", "remaining", "excess", "utilization"),
    [
        (1000, 700, 300, 0, "0.700000000000"),
        (1000, 1000, 0, 0, "1.000000000000"),
        (1000, 1200, 0, 200, "1.200000000000"),
        (0, 100, 0, 100, None),
        (None, 100, None, None, None),
        (1000, 0, 1000, 0, "0.000000000000"),
    ],
)
def test_independent_budget_thresholds(
    book, plan, actual, remaining, excess, utilization
):
    today = date.today().isoformat()
    route = ANALYTICS + f"/budgets/{today[:7]}/USD"
    bank = account(book, "Счёт бюджета")
    if actual:
        post(book, "expense", bank, actual, today, category_code="food")
    if plan is not None:
        result(book.put(route, headers=SYNTHETIC, json={"total_minor": str(plan)}))
    budget_view = result(book.get(route))["total"]
    assert budget_view["actual_minor"] == str(actual)
    assert budget_view["utilization"] == utilization
    assert budget_view["remaining_minor"] == (
        str(remaining) if remaining is not None else None
    )
    assert budget_view["excess_minor"] == (str(excess) if excess is not None else None)
    with book.app.state.engine.connect() as connection:
        assert (
            connection.exec_driver_sql(
                "SELECT amount_minor FROM monthly_budgets"
            ).scalar()
            == plan
        )
        assert (
            connection.exec_driver_sql(
                "SELECT COALESCE(SUM(amount_minor),0) FROM journal_lines WHERE category_code='food'"
            ).scalar()
            == actual
        )


def test_0004_upgrade_is_atomic_with_an_archived_posted_legacy_book(
    tmp_path, monkeypatch
):
    from alembic import command, op
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import inspect

    from backend.config import ROOT
    from backend.storage.database import immediate_transaction, make_engine, migrate

    engine = make_engine(Config(data_dir=tmp_path))
    config = AlembicConfig(str(ROOT / "backend/alembic.ini"))
    bank = uuid4().hex
    timestamp = "2024-01-01T10:00:00+00:00"
    ledger_command = json.dumps(
        {
            "type": "opening",
            "account_id": bank,
            "amount_minor": "12345",
            "effective_date": "2024-01-01",
        }
    )
    try:
        with immediate_transaction(engine) as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0003_ledger_integrity")
            connection.exec_driver_sql(
                "UPDATE preferences SET theme='light', sidebar_collapsed=1"
            )
            connection.exec_driver_sql(
                "INSERT INTO accounts (id,name,kind,currency_code,system_code,archived_at,created_at) VALUES (?,?,?,?,?,?,?)",
                [
                    (bank, "Архив", "bank", "USD", None, timestamp, timestamp),
                    (
                        "USD:opening",
                        "Капитал",
                        "equity",
                        "USD",
                        "opening",
                        None,
                        timestamp,
                    ),
                ],
            )
            connection.exec_driver_sql(
                "INSERT INTO financial_events (id,type,status,effective_date,recorded_at,command) "
                "VALUES (1,'opening','draft','2024-01-01',?,?)",
                (timestamp, ledger_command),
            )
            connection.exec_driver_sql(
                "INSERT INTO journal_lines (event_id,line_no,account_id,currency_code,amount_minor,role) "
                "VALUES (1,?,?,'USD',?,'opening')",
                [(1, bank, 12345), (2, "USD:opening", -12345)],
            )
            connection.exec_driver_sql(
                "UPDATE financial_events SET status='posted', posted_at=? WHERE id=1",
                (timestamp,),
            )

        def fingerprint(connection):
            columns = {
                "accounts": "id,name,kind,currency_code,system_code,archived_at,created_at,opening_zero_confirmed_on"
            }
            return {
                table: connection.exec_driver_sql(
                    f"SELECT {columns.get(table, '*')} FROM {table} ORDER BY 1, 2"
                ).all()
                for table in (
                    "preferences",
                    "accounts",
                    "financial_events",
                    "journal_lines",
                )
            }

        with engine.connect() as connection:
            original = fingerprint(connection)

        def interruption(*args, **kwargs):
            raise RuntimeError("synthetic interruption after new budget tables")

        with monkeypatch.context() as patch:
            patch.setattr(op, "create_index", interruption)
            with pytest.raises(RuntimeError, match="synthetic interruption"):
                migrate(engine)
        assert "monthly_budgets" not in inspect(engine).get_table_names()
        assert "parent_code" not in {
            column["name"]
            for column in inspect(engine).get_columns("ledger_categories")
        }
        with engine.connect() as connection:
            assert fingerprint(connection) == original
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == "0003_ledger_integrity"
            )
        with immediate_transaction(engine) as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0004_analytics_budget")
            connection.exec_driver_sql(
                "INSERT INTO monthly_budgets(month,currency_code,scope,amount_minor) VALUES ('2024-01','USD','',500)"
            )

        with monkeypatch.context() as patch:
            patch.setattr(op, "create_index", interruption)
            with pytest.raises(RuntimeError, match="synthetic interruption"):
                migrate(engine)
        assert "fx_observations" not in inspect(engine).get_table_names()
        assert "symbol" not in {
            column["name"] for column in inspect(engine).get_columns("currencies")
        }
        with engine.connect() as connection:
            assert fingerprint(connection) == original
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == "0004_analytics_budget"
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT amount_minor FROM monthly_budgets"
                ).scalar_one()
                == 500
            )

        migrate(engine)
        migrate(engine)
        with engine.connect() as connection:
            assert fingerprint(connection) == original
            assert (
                connection.exec_driver_sql(
                    "SELECT amount_minor FROM monthly_budgets"
                ).scalar_one()
                == 500
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == "0006_fx_provider_snapshots"
            )
            assert (
                connection.exec_driver_sql("PRAGMA integrity_check").scalar_one()
                == "ok"
            )
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            assert {"ix_analytics_posted_date"} <= {
                index["name"]
                for index in inspect(connection).get_indexes("financial_events")
            }
    finally:
        engine.dispose()


def test_demo_and_local_analytics_have_separate_data_and_origin_rules(book):
    before = result(book.get("/api/v1/dashboard"))
    bank = account(book, "Синтетический")
    post(book, "opening", bank, 13371337)
    assert result(book.get("/api/v1/dashboard")) == before
    response = book.get(ANALYTICS + "/dashboard", params=JAN)
    assert response.headers["Cache-Control"] == "no-store"
    assert metric(result(response), "net_worth") == "13371337"
    assert (
        book.get(
            ANALYTICS + "/dashboard", headers={"Host": "outside.example"}
        ).status_code
        == 400
    )
    preflight = book.options(
        ANALYTICS + "/budgets/2026-12/USD",
        headers={
            "Origin": "https://outside.example",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "X-Capital-Atlas-Data",
        },
    )
    assert "Access-Control-Allow-Origin" not in preflight.headers
