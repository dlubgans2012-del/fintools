from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import text

from backend.config import ROOT, Config
from backend.services import ledger
from backend.services.analytics import calendar_month, windows
from backend.storage.database import immediate_transaction, make_engine, migrate
from backend.tests import test_ledger as shared_ledger
from backend.tests.test_ledger import CASES, SYNTHETIC, account, event, headers

client = shared_ledger.client
BASE = "/api/v1/analytics"
LEDGER = "/api/v1/ledger"
START = "2025-01-01"
MONTH_END = "2025-01-31"


def api(client, path, **params):
    result = client.get(BASE + path, params=params)
    assert result.is_success, result.text
    assert result.headers["Cache-Control"] == "no-store"
    return result.json()


def period(client, start=START, end=MONTH_END, **params):
    return api(client, "/dashboard", period="custom", start=start, end=end, **params)


def value(report, key):
    return report["metrics"][key]["value"]


def post(engine, kind, bank, amount, *, day=START, **kwargs):
    return event(engine, kind, bank, str(amount), day=day, **kwargs)


def opening(engine, bank, amount, day="2024-12-31"):
    if int(amount):
        post(engine, "opening", bank, amount, day=day)
    else:
        ledger.confirm_opening_zero(engine, bank, date.fromisoformat(day))


def new_category(client, name, kind="expense", **fields):
    result = client.post(
        BASE + "/categories",
        json={"kind": kind, "name": name, **fields},
        headers=SYNTHETIC,
    )
    assert result.status_code == 201, result.text
    return result.json()["code"]


@pytest.mark.parametrize("case_id", ["NW005", "NW006", "NW007"])
def test_worth_change_on_historical_dates(client, case_id):
    sample = CASES[case_id]
    engine = client.app.state.engine
    bank = account(engine, "Кошелёк")
    opening(engine, bank, sample["input"]["start"])
    change = int(sample["input"]["end"]) - int(sample["input"]["start"])
    post(engine, "other_income", bank, change, salary_basis="gross", tax_minor="0")
    report = period(client)
    assert report["opening"]["net_worth"]["value"] == sample["input"]["start"]
    assert value(report, "net_worth") == sample["input"]["end"]
    assert value(report, "net_worth_change") == sample["expected"]["change"]
    actual = value(report, "net_worth_rate")
    expected = sample["expected"]["rate"]
    assert (Decimal(actual) if actual is not None else None) == (
        Decimal(expected) if expected is not None else None
    )
    assert report["metrics"]["net_worth_rate"]["status"] == (
        "ok" if expected else "undefined"
    )


def test_NW004_missing_opening_has_exact_known_subtotal(client):
    sample = CASES["NW004"]
    engine = client.app.state.engine
    bank = account(engine, "С остатком")
    missing = account(engine, "Без остатка")
    loan = account(engine, "Долг", "liability")
    post(engine, "opening", bank, sample["input"]["assets"][0])
    post(engine, "opening", loan, sample["input"]["liabilities"][0])
    report = api(client, "/dashboard", period="all")
    worth = report["metrics"]["net_worth"]
    assert worth == {
        "status": sample["expected"]["status"],
        "value": None,
        "known_subtotal": sample["expected"]["known_net_subtotal"],
        "reason": "opening_balances_unknown",
    }
    assert (
        next(row for row in report["accounts"] if row["id"] == missing)[
            "opening_status"
        ]
        == "unknown"
    )


@pytest.mark.parametrize("case_id", ["RES001", "RES002", "RES003"])
def test_savings_rate_matches_oracle(client, case_id):
    sample = CASES[case_id]
    engine = client.app.state.engine
    bank = account(engine, "Банк")
    if int(sample["input"]["disposable_cash_income"]):
        post(
            engine,
            "salary",
            bank,
            sample["input"]["disposable_cash_income"],
            salary_basis="net_only",
        )
    post(engine, "expense", bank, sample["input"]["consumption"], category_code="food")
    report = period(client)
    assert value(report, "savings_amount") == sample["expected"]["amount"]
    expected = sample["expected"]["rate"]
    actual = value(report, "savings_rate")
    assert (Decimal(actual) if actual is not None else None) == (
        Decimal(expected) if expected is not None else None
    )


def test_ACC007_income_and_ACC008_CFO_CFF_with_no_investments(client):
    engine = client.app.state.engine
    bank, wallet, loan = (
        account(engine, "Банк"),
        account(engine, "Кошелёк"),
        account(engine, "Долг", "liability"),
    )
    for account_id in (bank, wallet, loan):
        opening(engine, account_id, 0)
    data = CASES["ACC007"]["input"]
    gross = {"salary_basis": "gross", "tax_minor": "0"}
    other = new_category(client, "Прочее поступление", "income", income_source="other")
    post(engine, "salary", bank, data["salary"], recurrence="recurring", **gross)
    post(
        engine,
        "other_income",
        bank,
        data["passive"],
        category_code="bank_interest",
        recurrence="recurring",
        **gross,
    )
    post(
        engine,
        "other_income",
        bank,
        data["other_income"],
        category_code=other,
        recurrence="nonrecurring",
        **gross,
    )
    post(engine, "transfer", bank, data["own_transfer"], related=wallet)
    post(engine, "loan_draw", bank, data["loan"], related=loan)
    post(engine, "other_income", bank, "10000", draft=True)
    report = period(client)
    assert value(report, "income") == CASES["ACC007"]["expected"]["total_income"]
    assert [
        value(report, key)
        for key in (
            "active_income",
            "passive",
            "other_income",
            "recurring_income",
            "nonrecurring_income",
        )
    ] == ["4000", "200", "100", "4200", "100"]
    data = CASES["ACC008"]["input"]
    day = "2025-02-01"
    post(engine, "salary", bank, data["operating_in"], day=day, salary_basis="net_only")
    post(engine, "expense", bank, data["operating_out"], day=day, category_code="food")
    post(engine, "loan_draw", bank, data["loan_draw"], day=day, related=loan)
    report = period(client, day, "2025-02-28", basis="cash_received")
    assert value(report, "cfo") == CASES["ACC008"]["expected"]["cfo"]
    assert value(report, "cff") == CASES["ACC008"]["expected"]["cff"]
    assert value(report, "cash_flow") == "2000"
    assert value(report, "cfi") == "0"
    assert report["metrics"]["free_cash_flow"]["status"] == "unavailable"
    assert value(report, "free_cash_flow") is None


def test_cash_and_accrual_reconcile_separately(client):
    engine = client.app.state.engine
    bank, loan = account(engine, "Банк"), account(engine, "Долг", "liability")
    post(engine, "salary", bank, 4000, salary_basis="gross", tax_minor="500")
    post(
        engine, "other_income", bank, 600, category_code="rent", salary_basis="net_only"
    )
    post(engine, "loan_draw", bank, 1000, related=loan)
    post(engine, "interest_accrual", loan, 100)
    post(
        engine,
        "loan_payment",
        bank,
        200,
        interest_minor="30",
        related=loan,
        from_accrual=True,
    )
    accrual = period(client)
    cash = period(client, basis="cash_received")
    assert value(accrual, "income") is None
    assert accrual["metrics"]["income"]["known_subtotal"] == "4000"
    assert value(accrual, "expense") == "600"
    assert value(cash, "income") == "4100"
    assert value(cash, "expense") == "30"
    assert value(cash, "passive_received") == "600"
    assert value(cash, "interest_paid") == "30"
    assert value(cash, "principal_paid") == "200"
    assert value(cash, "cash_flow") == "4870"
    assert cash["metrics"]["passive_coverage"]["status"] == "provisional"
    assert cash["metrics"]["debt_to_income"]["status"] == "unavailable"
    for basis, expected in [("accrual", 100), ("cash_received", 30)]:
        rows = api(
            client,
            "/details/expense",
            period="custom",
            start=START,
            end=MONTH_END,
            category="interest",
            basis=basis,
        )["items"]
        assert sum(int(row["contribution_minor"]) for row in rows) == expected


def test_DATE001_history_and_paginated_details(client):
    engine = client.app.state.engine
    bank = account(engine, "Счёт")
    fixture = CASES["DATE001"]
    input_ = fixture["input"]
    for row in input_["events"]:
        post(
            engine,
            "salary",
            bank,
            10,
            day=row["date"],
            description=row["id"],
            salary_basis="gross",
            tax_minor="0",
        )
    args = {"period": "custom", "start": input_["start"], "end": MONTH_END, "limit": 1}
    first = api(client, "/details/income", **args)
    second = api(client, "/details/income", **args, cursor=first["next_cursor"])
    assert second["next_cursor"] is None
    items = first["items"] + second["items"]
    assert (
        sorted(row["description"] for row in items)
        == fixture["expected"]["included_ids"]
    )
    assert value(period(client), "income") == str(
        sum(int(row["contribution_minor"]) for row in items)
    )
    assert (
        client.get(BASE + "/details/income", params={"cursor": "invalid"}).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("day", "period_name", "expected_start", "prior_end"),
    [
        ("2024-02-29", "month", "2024-02-01", "2024-01-31"),
        ("2025-01-15", "previous_month", "2024-12-01", "2024-11-30"),
        ("2025-04-01", "quarter", "2025-04-01", "2025-01-01"),
        ("2025-01-01", "year", "2025-01-01", "2024-01-01"),
    ],
)
def test_calendar_windows(day, period_name, expected_start, prior_end):
    from backend.api.analytics_schemas import Filters

    current, previous = windows(
        None, Filters(period=period_name), date.fromisoformat(day)
    )
    assert current.start.isoformat() == expected_start
    assert previous.end.isoformat() == prior_end


def test_archived_account_and_category_restatement_on_both_dates(client):
    engine = client.app.state.engine
    bank, wallet = account(engine, "Архивный"), account(engine, "Активный")
    opening(engine, bank, 10000)
    opening(engine, wallet, 5000)
    category = new_category(client, "Курсы")
    original = post(engine, "expense", bank, 1200, category_code=category)
    month = calendar_month(date.today()).isoformat()[:7]
    before = period(client)
    assert value(before, "net_worth") == "13800"
    assert value(before, "expense") == "1200"
    assert client.put(
        LEDGER + f"/accounts/{bank}/archive", headers=SYNTHETIC
    ).is_success
    assert client.put(
        BASE + f"/categories/{category}/archive", headers=SYNTHETIC
    ).is_success
    url = LEDGER + f"/events/{original.id}/correction"
    body = original.command.model_dump(mode="json") | {
        "effective_date": "2025-02-02",
        "amount_minor": "1500",
        "correction_reason": "Уточнение",
    }
    changed = client.post(url, json=body | {"account_id": wallet}, headers=headers())
    assert (
        changed.status_code == 409
        and changed.json()["error"] == "correction_account_change_unconfirmed"
    )
    saved = client.post(url, json=body, headers=headers())
    assert saved.is_success, saved.text
    after = period(client)
    feb = period(client, "2025-02-01", "2025-02-28")
    assert value(after, "net_worth") == "15000"
    assert value(after, "expense") == "0"
    assert value(feb, "expense") == "1500"
    assert value(feb, "net_worth") == "13500"
    assert {
        row["id"]: (row["balance_minor"], row["archived"]) for row in feb["accounts"]
    } == {bank: ("8500", True), wallet: ("5000", False)}
    assert feb["expense_structure"][0]["archived"] is True
    assert api(client, "/budgets/2025-01/USD")["total"]["actual_minor"] == "0"
    assert api(client, "/budgets/2025-02/USD")["total"]["actual_minor"] == "1500"
    assert api(client, f"/budgets/{month}/USD")["has_plan"] is False
    details = api(
        client,
        "/details/expense",
        period="custom",
        start=START,
        end=MONTH_END,
        category=category,
    )
    assert {row["contribution_minor"] for row in details["items"]} == {"-1200", "1200"}
    assert saved.json()["replacement"]["command"]["account_id"] == bank
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
        assert not connection.exec_driver_sql("PRAGMA foreign_key_check").all()
        assert dict(
            connection.execute(
                text(
                    "SELECT account_id, SUM(amount_minor) FROM journal_lines WHERE account_id IN (:bank,:wallet) GROUP BY account_id"
                ),
                {"bank": bank, "wallet": wallet},
            ).all()
        ) == {bank: 8500, wallet: 5000}


@pytest.mark.parametrize(
    ("plan", "actual", "remaining", "excess", "rate"),
    [
        ("100", "100", "0", "0", "1.000000000000"),
        ("500", "100", "400", "0", "0.200000000000"),
        ("50", "100", "0", "50", "2.000000000000"),
        ("0", "100", "0", "100", None),
        (None, "100", None, None, None),
    ],
)
def test_budget_plan_fact(client, plan, actual, remaining, excess, rate):
    engine = client.app.state.engine
    bank = account(engine, "Банк")
    today = date.today().isoformat()
    month = today[:7]
    path = f"/budgets/{month}/USD"
    post(engine, "expense", bank, actual, category_code="food", day=today)
    if plan is not None:
        result = client.put(
            BASE + path,
            json={
                "total_minor": plan,
                "lines": [{"category_code": "food", "amount_minor": plan}],
            },
            headers=SYNTHETIC,
        )
        assert result.is_success, result.text
    result = api(client, path)
    row = result["total"]
    assert (
        row["actual_minor"],
        row["planned_minor"],
        row["remaining_minor"],
        row["excess_minor"],
        row["utilization"],
    ) == (actual, plan, remaining, excess, rate)
    assert result["lines"][0]["actual_minor"] == actual
    assert api(client, f"/budgets/{month}/VND")["total"]["actual_minor"] == "0"


def test_budget_children_refund_archive_edit_and_copy(client):
    engine = client.app.state.engine
    today = date.today()
    month, following = today.isoformat()[:7], calendar_month(today, 1).isoformat()[:7]
    bank = account(engine, "Кошелёк")
    child = new_category(client, "Фрукты", parent_code="food")
    day = today.isoformat()
    original = post(engine, "expense", bank, 90, day=day, category_code=child)
    post(engine, "refund", bank, 10, day=day, refund_of=original.id)
    post(engine, "expense", bank, 15, day=day, category_code="food")
    post(engine, "expense", bank, 17, day=day, category_code="health")
    assert client.patch(
        BASE + f"/categories/{child}",
        json={"name": "Фрукты и ягоды"},
        headers=SYNTHETIC,
    ).is_success
    assert client.put(
        BASE + f"/categories/{child}/archive", headers=SYNTHETIC
    ).is_success
    with pytest.raises(ledger.LedgerError, match="category_archived"):
        post(engine, "expense", bank, 1, day=day, category_code=child)
    details = api(client, "/details/expense", category="food", category_scope="direct")
    assert [row["contribution_minor"] for row in details["items"]] == ["15"]
    path = BASE + f"/budgets/{month}/USD"
    parent = {"category_code": "food", "amount_minor": "150"}
    overlapping = client.put(
        path,
        json={"lines": [parent, {"category_code": child, "amount_minor": "15"}]},
        headers=SYNTHETIC,
    )
    assert overlapping.status_code == 422
    payload = {"total_minor": "100", "lines": [parent]}
    assert client.put(path, json=payload).status_code == 422
    result = client.put(path, json=payload, headers=SYNTHETIC)
    assert result.is_success, result.text
    result = result.json()
    assert result["total"]["actual_minor"] == "112"
    assert result["unplanned_minor"] == "17"
    assert result["overallocated_minor"] == "50"
    assert result["lines"][0]["actual_minor"] == "95"
    new_plan = client.put(
        path, json=payload | {"total_minor": "160"}, headers=SYNTHETIC
    ).json()
    assert new_plan["overallocated_minor"] == "0"
    target = BASE + f"/budgets/{following}/USD/copy-previous"
    copied = client.post(target, headers=SYNTHETIC).json()
    assert (
        copied["total"]["planned_minor"] == "160"
        and copied["total"]["actual_minor"] == "0"
    )
    assert client.post(target, headers=SYNTHETIC).status_code == 409
    assert len(api(client, "/budgets")) == 2


def test_aggregate_overflow_and_currency_isolation(client):
    engine = client.app.state.engine
    bank, other, vnd = (
        account(engine, "Банк"),
        account(engine, "Резерв"),
        account(engine, "Донги", currency="VND"),
    )
    huge = 9223372036854775807
    for account_id in (bank, other):
        opening(engine, account_id, huge)
    opening(engine, vnd, 150000)
    report = period(client)
    assert value(report, "assets") == str(huge * 2)
    assert report["currencies"] == ["USD", "VND"] and report["mixed_currencies"]
    assert value(period(client, currency="VND"), "assets") == "150000"
    rows = api(client, "/details/asset")["items"]
    assert sum(int(row["contribution_minor"]) for row in rows) == huge * 2


def test_migrate_existing_ledger_and_restart(tmp_path):
    config = Config(data_dir=tmp_path)
    engine = make_engine(config)
    migration = AlembicConfig(str(ROOT / "backend/alembic.ini"))
    with immediate_transaction(engine) as connection:
        migration.attributes["connection"] = connection
        command.upgrade(migration, "0003_ledger_integrity")
        connection.exec_driver_sql(
            "INSERT INTO accounts (id,name,kind,currency_code,created_at,opening_zero_confirmed_on) "
            "VALUES ('legacy','Синтетика','bank','USD','2025-01-01T09:00:00+00:00','2025-01-01')"
        )
        connection.exec_driver_sql("UPDATE preferences SET theme='light'")
    engine.dispose()
    engine = make_engine(config)
    try:
        migrate(engine)
        migrate(engine)
        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT name,opening_zero_confirmed_on FROM accounts"
            ).one() == ("Синтетика", "2025-01-01")
            assert (
                connection.exec_driver_sql("SELECT theme FROM preferences").scalar_one()
                == "light"
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == "0006_fx_provider_snapshots"
            )
            assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
            assert not connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    finally:
        engine.dispose()
