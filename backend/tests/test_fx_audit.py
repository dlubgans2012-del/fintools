"""Independent fractional oracles and transport controls for the FX integration."""

import json
from datetime import date
from fractions import Fraction
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
from fastapi.testclient import TestClient

from backend.config import Config
from backend.main import create_app
from backend.services import fx_providers, ledger
from backend.tests.test_analytics_integration import account, post, result
from backend.tests.test_fx import (
    BASE,
    DAY,
    FX,
    SYNTHETIC,
    exchange,
    policy,
    quote,
    view,
)

OPEN = "2025-01-02"
SECOND = "2025-01-04"
END = "2025-01-05"


@pytest.fixture
def book(tmp_path):
    with TestClient(
        create_app(Config(data_dir=tmp_path)), base_url="http://localhost"
    ) as client:
        yield client


@pytest.mark.parametrize(
    "currency,balance,kind,before,after,open_usd,close_usd",
    [
        ("UZS", 100000000000, "bank", "12500", "13000", 8000000, 7692308),
        ("EUR", 1000000, "bank", "1.1", "1.2", 1100000, 1200000),
        ("EUR", 10000, "liability", "1.1", "1.2", -11000, -12000),
    ],
)
def test_revaluation_oracles_without_movements(
    book, currency, balance, kind, before, after, open_usd, close_usd
):
    aid = account(book, "Контроль валютного остатка", currency=currency, kind=kind)
    post(book, "opening", aid, balance, OPEN)
    pair = ("USD", currency) if currency == "UZS" else (currency, "USD")
    quote(book, *pair, before, OPEN)
    quote(book, *pair, after, END)
    audit = view(book, DAY, END)
    bridge = audit["bridge"]
    assert bridge["start_minor"] == str(open_usd)
    assert bridge["end_minor"] == str(close_usd)
    assert bridge["change_minor"] == str(close_usd - open_usd)
    assert bridge["components"]["revaluation"] == str(close_usd - open_usd)
    assert bridge["rounding_minor"] == "0"
    assert abs(Fraction(bridge["calculation_residual"])) < Fraction(1, 10**40)


def test_revaluation_oracle_with_movements_between_rates(book):
    eur = account(book, "Счёт EUR", currency="EUR")
    post(book, "opening", eur, 20000, OPEN)
    post(book, "salary", eur, 6000, DAY)
    post(book, "expense", eur, 2000, SECOND, category_code="food")
    post(book, "other_income", eur, 1000, END, category_code="dividends")
    for day, value in ((OPEN, "1.2"), (DAY, "1.3"), (SECOND, "1.15"), (END, "1.4")):
        quote(book, "EUR", "USD", value, day)
    audit = view(book, DAY, END)
    # 200×(+.10) + 260×(-.15) + 240×(+.25) = 41 USD.
    # 60×1.30 − 20×1.15 + 10×1.40 = 69 USD in recognized movements.
    assert audit["bridge"]["components"] == {
        "operations": "6900",
        "openings": "0",
        "execution": "0",
        "fees": "0",
        "revaluation": "4100",
    }
    assert audit["bridge"]["start_minor"] == "24000"
    assert audit["bridge"]["end_minor"] == "35000"
    assert audit["bridge"]["change_minor"] == "11000"
    assert audit["bridge"]["rounding_minor"] == "0"
    assert {
        k: audit["flows"][k]["value"]
        for k in (
            "income",
            "active_income",
            "passive",
            "expense",
            "cash_flow",
            "savings_rate",
        )
    } == {
        "income": "9200",
        "active_income": "7800",
        "passive": "1400",
        "expense": "2300",
        "cash_flow": "6900",
        "savings_rate": "0.750000000000",
    }


def test_exchange_budget_and_bridge_oracle(book):
    today = date.today().isoformat()
    usd, eur = account(book, "Счёт USD"), account(book, "Счёт EUR", currency="EUR")
    post(book, "opening", usd, 50000, OPEN)
    post(book, "opening", eur, 10000, OPEN)
    quote(book, "EUR", "USD", "1.1", OPEN)
    quote(book, "EUR", "USD", "1.1", today)
    path = BASE + f"/analytics/budgets/{today[:7]}/USD"
    result(book.put(path, headers=SYNTHETIC, json={"total_minor": "1000"}))
    trade = exchange(
        book, usd, eur, effective_date=today, fee_minor="200", exchange_rate="0.9"
    )
    budget = result(book.get(path))
    assert budget["total"]["actual_minor"] == "200"
    audit = view(book, today, today)
    assert audit["capital"]["net_worth"]["value"] == "60700"
    assert audit["flows"]["income"]["value"] == "0"
    assert audit["flows"]["expense"]["value"] == "200"
    assert audit["bridge"]["components"]["execution"] == "-100"
    assert audit["bridge"]["components"]["fees"] == "-200"
    assert audit["bridge"]["change_minor"] == "-300"
    assert {row["currency"]: row["native_minor"] for row in audit["accounts"]} == {
        "USD": "39800",
        "EUR": "19000",
    }
    policy(book, base_currency="EUR")
    assert result(book.get(path)) == budget
    with book.app.state.engine.connect() as db:
        legs = db.exec_driver_sql(
            "SELECT currency_code, sum(amount_minor), count(*) FROM journal_lines WHERE event_id=? GROUP BY currency_code",
            (trade["id"],),
        ).all()
        assert legs == [("EUR", 0, 2), ("USD", 0, 4)]
        assert db.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
        assert not db.exec_driver_sql("PRAGMA foreign_key_check").all()


def test_six_bases_recalculate_from_native_amounts_and_persist(book):
    per_unit_uzs = {
        "USD": Fraction(12500),
        "EUR": Fraction(15000),
        "RUB": Fraction(140),
        "UZS": Fraction(1),
        "THB": Fraction(400),
        "VND": Fraction(1, 2),
    }
    native = {
        "USD": 1211,
        "EUR": 157,
        "RUB": -29,
        "UZS": 120123,
        "THB": 189,
        "VND": 97531,
    }
    for code, value in native.items():
        exponent = 0 if code == "VND" else 2
        aid = account(book, "Контроль " + code, currency=code)
        post(book, "opening", aid, value * 10**exponent, OPEN)
        if code != "UZS":
            quote(
                book,
                code,
                "UZS",
                "0.5" if code == "VND" else str(per_unit_uzs[code]),
                OPEN,
            )
    as_uzs = sum(value * per_unit_uzs[code] for code, value in native.items())
    snapshots = []
    for base in (*native, "USD"):
        policy(book, base_currency=base)
        audit = view(book, DAY, END, include_inputs=True)
        expected = round(
            as_uzs / per_unit_uzs[base] * 10 ** (0 if base == "VND" else 2)
        )
        assert audit["capital"]["net_worth"]["value"] == str(expected)
        assert audit["flows"]["income"]["value"] == "0"
        snapshots.append((audit["accounts"], audit["capital"], audit["event_ids"]))
    assert snapshots[0] == snapshots[-1]
    assert len({tuple(snapshot[2]) for snapshot in snapshots}) == 1
    config_path = book.app.state.engine.url.database
    with TestClient(
        create_app(Config(data_dir=Path(config_path).parent)),
        base_url="http://localhost",
    ) as restarted:
        assert result(restarted.get(FX + "/settings"))["base_currency"] == "USD"
        assert view(restarted, DAY, END)["capital"] == snapshots[-1][1]


@pytest.mark.parametrize(
    "fault, attempts",
    [
        (403, 1),
        (404, 1),
        (429, 2),
        (500, 2),
        ("retry-after", 1),
        ("timeout", 2),
        ("network", 2),
    ],
)
def test_provider_transport_policy_and_request_contents(monkeypatch, fault, attempts):
    requests = []

    class Transport:
        def open(self, request, timeout):
            requests.append(
                (
                    request.full_url,
                    request.get_method(),
                    request.data,
                    request.header_items(),
                    timeout,
                )
            )
            if fault == "timeout":
                raise TimeoutError
            if fault == "network":
                raise URLError("service unavailable")
            if fault == "retry-after":
                raise HTTPError(
                    request.full_url, 429, "busy", {"Retry-After": "60"}, None
                )
            raise HTTPError(request.full_url, fault, "synthetic error", {}, None)

    monkeypatch.setattr(fx_providers, "build_opener", lambda *args: Transport())
    monkeypatch.setattr(fx_providers, "sleep", lambda _: None)
    url = fx_providers.PROVIDERS["cbu"].url(date.fromisoformat(DAY))
    with pytest.raises(ledger.LedgerError, match="fx_provider_unavailable"):
        fx_providers.fetch(url)
    assert (
        requests
        == [
            (
                f"https://cbu.uz/en/arkhiv-kursov-valyut/json/all/{DAY}/",
                "GET",
                None,
                [("User-agent", "CapitalAtlas/1.0")],
                7,
            )
        ]
        * attempts
    )


@pytest.mark.parametrize(
    "payload", [b"{bad JSON", b"{}", b"[]", b'[{"Ccy":"EUR"}]', b"zero", b"negative"]
)
def test_provider_bad_response_never_discards_manual_rates(book, monkeypatch, payload):
    policy(book, allow_downloads=True)
    quote(book, "EUR", "USD", "1.25")
    if payload in (b"zero", b"negative"):
        payload = json.dumps(
            [
                {"Ccy": "USD", "Nominal": 1, "Rate": "12500", "Date": "03.01.2025"},
                {
                    "Ccy": "EUR",
                    "Nominal": 1,
                    "Rate": "0" if payload == b"zero" else "-10",
                    "Date": "03.01.2025",
                },
            ]
        ).encode()
    monkeypatch.setattr(fx_providers, "fetch", lambda _: payload)
    res = book.post(FX + "/downloads", headers=SYNTHETIC, json={"on": DAY})
    assert res.status_code == 502 and res.json()["error"] == "fx_provider_invalid"
    assert len(result(book.get(FX + "/quotes"))) == 1
    assert view(book)["quote_ids"] == []
    assert (
        result(
            book.get(
                FX + "/rate",
                params={"from_currency": "EUR", "to_currency": "USD", "on": DAY},
            )
        )["rate"]
        == "1.25"
    )
    with book.app.state.engine.connect() as db:
        assert (
            db.exec_driver_sql(
                "SELECT count(*) FROM fx_provider_responses"
            ).scalar_one()
            == 0
        )


def test_provider_rejects_dtd_in_utf16_and_retries_only_transient_failures():
    content = '<!DOCTYPE ValCurs []><ValCurs Date="03.01.2025"/>'.encode("utf-16")
    with pytest.raises(ValueError, match="Unsupported XML document type"):
        fx_providers.cbr_rows(content)


@pytest.mark.parametrize(
    "period,expected_start",
    [("month", "2025-12-01"), ("quarter", "2025-10-01"), ("year", "2025-01-01")],
)
def test_consolidated_calendar_closes_on_the_last_day(
    book, monkeypatch, period, expected_start
):
    from backend.services import valuation

    class December(date):
        @classmethod
        def today(cls):
            return cls(2025, 12, 31)

    monkeypatch.setattr(valuation, "date", December)
    eur = account(book, "Контроль границ EUR", currency="EUR")
    post(book, "opening", eur, 10000, "2024-12-31")
    post(book, "salary", eur, 1000, "2025-01-01")
    post(book, "salary", eur, 2000, "2025-10-01")
    post(book, "salary", eur, 3000, "2025-12-01")
    post(book, "expense", eur, 1000, "2025-12-31", category_code="food")
    for day, rate in (
        ("2024-12-31", "1"),
        ("2025-01-01", "1"),
        ("2025-10-01", "1.1"),
        ("2025-12-01", "1.2"),
        ("2025-12-31", "1.3"),
    ):
        quote(book, "EUR", "USD", rate, day)
    actual = result(book.get(FX + "/valuation", params={"period": period}))
    assert actual["window"] == {"start": expected_start, "end": "2025-12-31"}
    assert actual["capital"]["net_worth"]["value"] == "19500"
    assert (
        actual["flows"]["income"]["value"]
        == {"month": "3600", "quarter": "5800", "year": "6800"}[period]
    )
    assert actual["flows"]["expense"]["value"] == "1300"


def test_0006_interrupted_upgrade_preserves_0005_quotes_and_restarts(
    tmp_path, monkeypatch
):
    from alembic import command, op
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import inspect

    from backend.config import ROOT
    from backend.services import fx
    from backend.storage.database import immediate_transaction, make_engine, migrate

    engine = make_engine(Config(data_dir=tmp_path))
    config = AlembicConfig(str(ROOT / "backend/alembic.ini"))
    try:
        with immediate_transaction(engine) as db:
            config.attributes["connection"] = db
            command.upgrade(config, "0005_multicurrency")
            fx.record_quote(
                db,
                source_id="manual",
                dataset_key="audit",
                from_currency="EUR",
                to_currency="USD",
                rate_date=date.fromisoformat(DAY),
                source_rate="1.25",
                source_unit="1",
                source_label="Синтетическая книга",
                quote_type="manual",
                retrieved_at=fx.now(),
                manual_reason="Контроль",
            )
            original = db.exec_driver_sql("SELECT * FROM fx_observations").all()

        def interruption(*_args, **_kwargs):
            raise RuntimeError("synthetic failure after storing provider table")

        with monkeypatch.context() as patched:
            patched.setattr(op, "execute", interruption)
            with pytest.raises(RuntimeError, match="synthetic failure"):
                migrate(engine)
        assert "fx_provider_responses" not in inspect(engine).get_table_names()
        with engine.connect() as db:
            assert (
                db.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == "0005_multicurrency"
            )
            assert db.exec_driver_sql("SELECT * FROM fx_observations").all() == original
        migrate(engine)
        migrate(engine)
        with engine.connect() as db:
            assert (
                db.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == "0006_fx_provider_snapshots"
            )
            assert db.exec_driver_sql("SELECT * FROM fx_observations").all() == original
            assert db.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
            assert not db.exec_driver_sql("PRAGMA foreign_key_check").all()
    finally:
        engine.dispose()


def test_cbr_nominal_one_hundred_and_explicit_manual_override(book, monkeypatch):
    policy(book, allow_downloads=True, provider="cbr")
    body = (
        '<ValCurs Date="03.01.2025">'
        "<Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Value>100,00</Value></Valute>"
        "<Valute><CharCode>VND</CharCode><Nominal>100</Nominal><Value>0,40</Value></Valute>"
        "</ValCurs>"
    ).encode("cp1251")
    monkeypatch.setattr(
        fx_providers,
        "fetch",
        lambda url: (
            body
            if url == "https://www.cbr.ru/scripts/XML_daily.asp?date_req=03/01/2025"
            else b""
        ),
    )
    result(book.post(FX + "/downloads", headers=SYNTHETIC, json={"on": DAY}))
    params = {"from_currency": "VND", "to_currency": "USD", "on": DAY}
    fetched = result(book.get(FX + "/rate", params=params))
    assert fetched["rate"] == "0.00004" and fetched["origin"] == "primary"
    override = quote(book, "VND", "USD", "0.00005")
    current = result(book.get(FX + "/rate", params=params))
    assert current["rate"] == "0.00005" and current["quotes"][0]["id"] == override["id"]
    policy(book, allow_downloads=False)
    assert result(book.get(FX + "/rate", params=params)) == current
    assert (
        book.post(FX + "/downloads", headers=SYNTHETIC, json={"on": DAY}).status_code
        == 403
    )


def test_large_offsetting_positions_are_net_valued_before_rounding(book):
    cash = account(book, "Положительная позиция", currency="EUR")
    debt = account(book, "Отрицательная позиция", currency="EUR", kind="liability")
    post(book, "opening", cash, 9223372036854775807, OPEN)
    post(book, "opening", debt, 9223372036854775806, OPEN)
    precise_rate = "1234567890123456789012345678901.5"
    quote(book, "EUR", "USD", precise_rate, OPEN)
    audit = view(book)
    expected = str(round(Fraction(precise_rate)))
    assert audit["capital"]["net_worth"]["value"] == expected
    assert audit["structure"][0]["base_net_minor"] == expected
    assert audit["bridge"]["start_minor"] == expected
    assert audit["bridge"]["end_minor"] == expected
    assert audit["bridge"]["change_minor"] == "0"
