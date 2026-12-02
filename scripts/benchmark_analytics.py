"""Benchmark 03.2 reporting against disposable books of synthetic journal entries.

Run from the repository root with the test dependencies installed:
    python -m scripts.benchmark_analytics
"""

import argparse
import json
import os
import platform
import socket
import sqlite3
import statistics
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from itertools import cycle
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep

import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import insert, update

from backend.api.analytics_schemas import Filters, Window
from backend.api.ledger_schemas import CreateAccount
from backend.config import ROOT, Config
from backend.main import create_app
from backend.services import analytics, category_catalog, fx, ledger
from backend.storage.database import immediate_transaction
from backend.storage.ledger import events, journal_lines


def seed(engine, count, window, currency_codes=("USD",)):
    banks = {}
    for code in currency_codes:
        bank = ledger.create_account(
            engine,
            CreateAccount(
                name=f"Синтетический банк {code}", kind="bank", currency_code=code
            ),
            f"benchmark-{code}",
        ).id
        ledger.confirm_opening_zero(engine, bank, window.start)
        banks[code] = bank
    timestamp = datetime.now(UTC).isoformat()
    days = (window.end - window.start).days + 1
    types = [
        ("salary", "salary", "operating_income", -62500),
        ("expense", "food", "operating_expense", 1850),
        ("expense", "housing", "operating_expense", 21000),
        ("other_income", "bank_interest", "operating_income", -850),
        ("expense", "transport", "operating_expense", 930),
    ]
    with immediate_transaction(engine) as connection:
        system_accounts = {
            (code, currency): ledger.system_account(connection, currency, code)
            for _, code, _, _ in types
            for currency in currency_codes
        }
        for start in range(0, count, 2000):
            commands, lines = [], []
            for index in range(start, min(start + 2000, count)):
                kind, code, role, amount = types[(index + index // days) % len(types)]
                currency = currency_codes[index % len(currency_codes)]
                bank = banks[currency]
                day = window.start + timedelta(days=index % days)
                commands.append(
                    {
                        "id": index + 1,
                        "type": kind,
                        "status": "draft",
                        "effective_date": day,
                        "recorded_at": timestamp,
                        "command": json.dumps(
                            {
                                "type": kind,
                                "effective_date": day.isoformat(),
                                "account_id": bank,
                                "amount_minor": str(abs(amount)),
                                "salary_basis": "gross" if amount < 0 else None,
                                "tax_minor": "0" if amount < 0 else None,
                                "category_code": code,
                            }
                        ),
                    }
                )
                for number, account_id, value, category in (
                    (1, bank, -amount, None),
                    (2, system_accounts[code, currency], amount, code),
                ):
                    lines.append(
                        {
                            "event_id": index + 1,
                            "line_no": number,
                            "account_id": account_id,
                            "currency_code": currency,
                            "amount_minor": value,
                            "role": role,
                            "category_code": category,
                        }
                    )
            connection.execute(insert(events), commands)
            connection.execute(insert(journal_lines), lines)
        connection.execute(update(events).values(status="posted", posted_at=timestamp))
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
        assert not connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    return banks


def measure(action, repeats):
    action()
    samples = []
    for _ in range(repeats):
        begin = perf_counter()
        action()
        samples.append(round(1000 * (perf_counter() - begin), 2))
    return {"median_ms": round(statistics.median(samples), 2), "samples_ms": samples}


def browser_samples(config, repeats, report_mode="native"):
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise RuntimeError("Build the application before measuring Chromium.")
    server = uvicorn.Server(
        uvicorn.Config(create_app(config), log_level="error", access_log=False)
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("Benchmark server stopped during startup.")
                sleep(0.1)
            else:
                raise RuntimeError("Benchmark server startup timed out.")
            result = subprocess.run(
                [
                    "node",
                    str(ROOT / "scripts/benchmark_analytics_browser.mjs"),
                    str(port),
                    str(repeats),
                    report_mode,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            samples = json.loads(result.stdout)
            return {
                "median_ms": round(statistics.median(samples), 2),
                "samples_ms": samples,
            }
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def benchmark(count, repeats, browser):
    today = date.today()
    window = Window(start=today - timedelta(days=364), end=today)
    filters = Filters(
        period="custom", start=window.start, end=window.end, basis="cash_received"
    )
    params = filters.model_dump(mode="json", exclude_none=True)
    with TemporaryDirectory(prefix="atlas-benchmark-") as temp:
        config = Config(data_dir=Path(temp))
        app = create_app(config, frontend_dir=Path(temp))
        with TestClient(app, base_url="http://localhost") as client:
            engine = app.state.engine
            seed(engine, count, window)
            client.put(
                f"/api/v1/analytics/budgets/{today:%Y-%m}/USD",
                headers={"X-Capital-Atlas-Data": "synthetic"},
                json={
                    "total_minor": "8000000",
                    "lines": [{"category_code": "food", "amount_minor": "2000000"}],
                },
            ).raise_for_status()

            def endpoint(path, **query):
                response = client.get("/api/v1/analytics" + path, params=query)
                response.raise_for_status()
                return response.json()

            def financial_kpis():
                with engine.connect() as connection:
                    catalog = category_catalog.read_categories(connection)
                    total, _ = analytics.monthly_report(
                        connection, filters, window, catalog
                    )
                    return total.metrics()

            def capital_trend():
                with engine.connect() as connection:
                    capital = analytics.Capital(
                        connection, filters, window.start, window.end
                    )
                    balances = capital.initial.copy()
                    result = []
                    for month in analytics.month_windows(window):
                        for account, amount in capital.changes[
                            month.start.isoformat()[:7]
                        ].items():
                            balances[account] += amount
                        result.append(capital.snapshot(balances, month.end))
                    return result

            sample = endpoint("/dashboard", **params)
            assert sample["metrics"]["net_worth"]["value"] is not None
            assert len(endpoint("/details/expense", **params, limit=30)["items"]) == 30
            measurements = {
                "events": count,
                "journal_lines": 2 * count,
                "database_bytes": Config(data_dir=Path(temp))
                .database_path()
                .stat()
                .st_size,
                "dashboard_api": measure(
                    lambda: endpoint("/dashboard", **params), repeats
                ),
                "flow_kpis": measure(financial_kpis, repeats),
                "capital_trend": measure(capital_trend, repeats),
                "income_expenses_api": measure(
                    lambda: endpoint("/cash-flow", **params), repeats
                ),
                "first_30_detail_api": measure(
                    lambda: endpoint("/details/expense", **params, limit=30), repeats
                ),
                "budget_plan_fact_api": measure(
                    lambda: endpoint(f"/budgets/{today:%Y-%m}/USD"), repeats
                ),
            }

        if browser:
            measurements["dashboard_chromium"] = browser_samples(config, repeats)
        return measurements


def benchmark_fx(count, repeats, browser):
    today = date.today()
    start = today - timedelta(days=364)
    window = Window(start=start, end=today)
    quotes = {
        "EUR": "1.1",
        "RUB": "0.012",
        "UZS": "0.00008",
        "THB": "0.03",
        "VND": "0.00004",
    }
    with TemporaryDirectory(prefix="atlas-fx-benchmark-") as temp:
        config = Config(data_dir=Path(temp))
        app = create_app(config, frontend_dir=Path(temp))
        with TestClient(app, base_url="http://localhost") as client:
            engine = app.state.engine
            accounts = seed(engine, count, window, ("USD", *quotes))
            with immediate_transaction(engine) as connection:
                for offset, suffix in zip(range(0, 365, 5), cycle(("0", "1", "2"))):
                    for code, rate in quotes.items():
                        fx.record_quote(
                            connection,
                            source_id="manual",
                            dataset_key="benchmark",
                            from_currency=code,
                            to_currency="USD",
                            rate_date=start + timedelta(days=offset),
                            source_rate=rate + suffix,
                            source_unit="1",
                            source_label="Синтетические курсы",
                            quote_type="manual",
                            manual_reason="Benchmark",
                            retrieved_at=fx.now(),
                        )

            def valuation(**params):
                response = client.get(
                    "/api/v1/fx/valuation", params={"period": "all", **params}
                )
                response.raise_for_status()
                value = response.json()
                assert value["capital"]["net_worth"]["value"] is not None
                assert value["bridge"]["change_minor"] is not None
                return value

            def switch_base():
                current = client.get("/api/v1/fx/settings").json()
                updated = client.put(
                    "/api/v1/fx/settings",
                    headers={"X-Capital-Atlas-Data": "synthetic"},
                    json={
                        "base_currency": "EUR"
                        if current["base_currency"] == "USD"
                        else "USD",
                        "max_age_days": 7,
                        "allow_downloads": False,
                        "provider": "cbu",
                    },
                )
                updated.raise_for_status()
                assert valuation()["currency"] == updated.json()["base_currency"]

            sample = valuation()
            assert len(sample["history"]) >= 12 and len(sample["accounts"]) == 6
            measurements = {
                "events": count,
                "journal_lines": 2 * count,
                "historical_quotes": 365,
                "database_bytes": config.database_path().stat().st_size,
                "valuation_with_history_and_bridge_api": measure(valuation, repeats),
                "change_base_and_recalculate_api": measure(switch_base, repeats),
                "change_period_api": measure(
                    lambda: valuation(period="quarter"), repeats
                ),
                "single_account_with_history_api": measure(
                    lambda: valuation(account=accounts["EUR"]), repeats
                ),
            }
        if browser:
            measurements["dashboard_chromium"] = browser_samples(
                config, repeats, "consolidated"
            )
        return measurements


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser",
        action="store_true",
        help="also measure loopback Chromium with the built frontend",
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--fx",
        action="store_true",
        help="measure six-currency reports and historic rates",
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("at least one measurement is required")
    print(
        json.dumps(
            {
                "environment": {
                    "platform": platform.platform(),
                    "python": sys.version.split()[0],
                    "sqlite": sqlite3.sqlite_version,
                    "logical_cpus": os.cpu_count(),
                },
                "benchmark": [
                    (benchmark_fx if args.fx else benchmark)(
                        count, args.repeats, args.browser
                    )
                    for count in [1000, 10000, 100000]
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
