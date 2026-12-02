"""Independent FX oracles through the browser-facing API and posted ledger."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api.fx_schemas import QuoteDownload
from backend.config import ROOT, Config
from backend.main import create_app
from backend.services import fx_providers, ledger
from backend.storage.fx import observations
from backend.storage.ledger import events
from backend.tests.test_analytics_integration import (
    SYNTHETIC,
    account,
    headers,
    post,
    result,
)

BASE = "/api/v1"
DAY = "2025-01-03"
FX = BASE + "/fx"
EVENTS = BASE + "/ledger/events"
CASES = {
    case["id"]: case
    for case in json.loads(
        (
            ROOT / "docs/financial_methodology/docs/13_financial_test_cases.json"
        ).read_text(encoding="utf-8")
    )["cases"]
}


@pytest.fixture
def book(tmp_path):
    with TestClient(
        create_app(Config(data_dir=tmp_path)), base_url="http://localhost"
    ) as client:
        yield client


def quote(book, src, target, value, on=DAY, **extra):
    return result(
        book.post(
            FX + "/quotes",
            headers=SYNTHETIC,
            json={
                "from_currency": src,
                "to_currency": target,
                "rate": value,
                "rate_date": on,
                "source_label": "Синтетическая котировка",
                "manual_reason": "Независимая сверка",
                **extra,
            },
        )
    )


def rate(book, src, target, on=DAY, **extra):
    return result(
        book.get(
            FX + "/rate",
            params={
                "from_currency": src,
                "to_currency": target,
                "on": on,
                **extra,
            },
        )
    )


def policy(book, **patch):
    current = result(book.get(FX + "/settings"))
    body = {
        key: current[key]
        for key in ("base_currency", "max_age_days", "provider", "allow_downloads")
    }
    return result(book.put(FX + "/settings", headers=SYNTHETIC, json=body | patch))


def view(book, start=DAY, end=DAY, **attrs):
    return result(
        book.get(
            FX + "/valuation",
            params={
                "period": "custom",
                "start": start,
                "end": end,
                **attrs,
            },
        )
    )


def exchange_request(src, target, **fields):
    return {
        "type": "exchange",
        "effective_date": DAY,
        "account_id": src,
        "related_account_id": target,
        "amount_minor": "10000",
        "received_minor": "9000",
        **fields,
    }


def exchange(book, src, target, **fields):
    return result(
        book.post(
            EVENTS, headers=headers(), json=exchange_request(src, target, **fields)
        )
    )


def test_FX009_identity_without_quotes(book):
    fixture = CASES["FX009"]
    bank = account(book, "Банк")
    post(book, "opening", bank, 12345, DAY)
    selected = rate(book, "USD", "USD")
    assert (
        selected["rate"] == fixture["expected"]["rate"]
        and selected["status"] == "identity"
    )
    assert view(book)["capital"]["net_worth"]["value"] == "12345"


def test_FX001_direct_and_inverse(book):
    fixture = CASES["FX001"]
    bank = account(book, "EUR", currency="EUR")
    post(book, "opening", bank, 100000, DAY)
    stored = quote(book, "EUR", "USD", fixture["input"]["base_per_currency"])
    assert rate(book, "EUR", "USD")["quotes"][0]["id"] == stored["id"]
    assert view(book)["capital"]["assets"]["value"] == str(
        int(fixture["expected"]["value"]) * 100
    )
    reverse = rate(book, "USD", "EUR")
    assert reverse["kind"] == "inverse" and abs(
        Decimal(reverse["rate"]) * Decimal("1.1") - 1
    ) < Decimal("1e-27")


def test_FX002_and_FX003_nominal_and_same_snapshot_cross(book):
    nominal = CASES["FX002"]
    quote(
        book,
        "VND",
        "UZS",
        nominal["input"]["rate"],
        source_unit=nominal["input"]["nominal"],
    )
    assert rate(book, "VND", "UZS")["rate"] == nominal["expected"]["quote_per_unit"]
    pair = CASES["FX003"]
    left = quote(book, "USD", "UZS", pair["input"]["uzs_per_usd"])
    assert rate(book, "EUR", "USD")["rate"] is None
    quote(book, "EUR", "UZS", pair["input"]["uzs_per_eur"], "2025-01-02")
    assert rate(book, "EUR", "USD")["rate"] is None
    right = quote(book, "EUR", "UZS", pair["input"]["uzs_per_eur"])
    cross = rate(book, "EUR", "USD")
    assert cross["kind"] == "cross"
    assert cross["rate"] == pair["expected"]["usd_per_eur"]
    assert {item["id"] for item in cross["quotes"]} == {left["id"], right["id"]}


def test_manual_cross_requires_matching_source_and_unambiguous_direction(book):
    quote(book, "USD", "UZS", "12000", source_label="Документ A")
    quote(book, "EUR", "UZS", "13200", source_label="Документ B")
    assert rate(book, "EUR", "USD")["status"] == "missing"
    quote(book, "EUR", "UZS", "13200", source_label="Документ A")
    assert rate(book, "EUR", "USD")["rate"] == "1.1"
    reverse = book.post(
        FX + "/quotes",
        headers=SYNTHETIC,
        json={
            "from_currency": "UZS",
            "to_currency": "USD",
            "rate": "0.0001",
            "rate_date": DAY,
            "source_label": "документ  a",
            "manual_reason": "Проверка пары",
        },
    )
    assert (
        reverse.status_code == 409
        and reverse.json()["error"] == "fx_reverse_quote_exists"
    )


def test_FX004_partial_consolidated_assets_and_debt(book):
    base = account(book, "USD")
    other = account(book, "UZS", currency="UZS")
    debt = account(book, "Долг", currency="EUR", kind="liability")
    for aid, total in ((base, 2500), (other, 100000), (debt, 1200)):
        post(book, "opening", aid, total, DAY)
    quote(book, "EUR", "USD", "1.2")
    data = view(book)
    assert data["capital"]["assets"] == {
        "value": None,
        "known_subtotal": "2500",
        "status": "incomplete",
        "reason": ["missing_fx"],
    }
    assert data["capital"]["liabilities"]["value"] == "1440"
    assert data["capital"]["net_worth"]["value"] is None
    assert data["capital"]["net_worth"]["known_subtotal"] == "1060"
    assert data["coverage"] == {"positions": 3, "valued": 2}
    assert data["missing_pairs"][0]["from_currency"] == "UZS"


def test_FX005_FX006_weekend_and_future_quote_policy(book, monkeypatch):
    from backend.services import fx

    policy(book, max_age_days=4)
    first = CASES["FX005"]
    clocks = iter(
        [
            row["recorded_at"].replace("Z", ".000000+00:00")
            for row in first["input"]["quotes"]
            for _ in range(2)
        ]
    )
    last = "2025-01-06T20:00:00.000000+00:00"
    # Freeze observation knowledge timestamps without changing the API's clock.
    monkeypatch.setattr(fx, "now", lambda: next(clocks, last))
    before = quote(book, "EUR", "USD", "1.1")
    quote(book, "EUR", "USD", "1.2", "2025-01-06")
    selected = rate(
        book,
        "EUR",
        "USD",
        first["input"]["valuation_date"],
        known_at=first["input"]["known_at"],
    )
    assert selected["rate"] == first["expected"]["rate"]
    assert selected["age_days"] == first["expected"]["age_days"]
    assert selected["quotes"][0]["id"] == before["id"]
    assert rate(book, "EUR", "USD", "2025-01-02")["status"] == "missing"
    assert rate(book, "EUR", "USD", "2025-01-05")["age_days"] == 2
    old = rate(
        book,
        "EUR",
        "USD",
        CASES["FX006"]["input"]["valuation_date"],
        known_at="2025-01-04T23:59:59Z",
    )
    assert (
        old["status"] == "stale"
        and old["age_days"] == CASES["FX006"]["expected"]["age_days"]
    )
    assert rate(book, "EUR", "USD", "2025-01-20", mode="strict")["rate"] is None


@pytest.mark.parametrize(
    ("fee_place", "expected"),
    [("source", "-200"), ("target", "-220"), ("third", "-50"), ("none", "0")],
)
def test_exchange_preview_posting_fees_and_synthetic_balance(book, fee_place, expected):
    usd = account(book, "USD")
    eur = account(book, "EUR", currency="EUR")
    vnd = account(book, "VND", currency="VND")
    for aid, total in ((usd, 100000), (eur, 10000), (vnd, 100000)):
        post(book, "opening", aid, total, "2025-01-02")
    quote(book, "EUR", "USD", "1.10", "2025-01-02")
    quote(book, "VND", "USD", "0.00005", "2025-01-02")
    fee = "0" if fee_place == "none" else "10000" if fee_place == "third" else "200"
    account_fee = {"source": None, "target": eur, "third": vnd, "none": None}[fee_place]
    body = exchange_request(
        usd, eur, fee_minor=fee, fee_account_id=account_fee, exchange_rate="0.9"
    )
    preview = result(
        book.post(BASE + "/ledger/exchange-preview", headers=SYNTHETIC, json=body)
    )
    assert preview["actual_rate"] == "0.9"
    assert (
        preview["fee_currency"]
        == {"source": "USD", "target": "EUR", "third": "VND", "none": None}[fee_place]
    )
    with book.app.state.engine.connect() as connection:
        assert (
            connection.exec_driver_sql(
                "SELECT count(*) FROM accounts WHERE system_code='fx-clearing'"
            ).scalar_one()
            == 0
        )
    shared = headers()
    booking = result(book.post(EVENTS, headers=shared, json=body))
    repeated = result(book.post(EVENTS, headers=shared, json=body))
    assert booking["id"] == repeated["id"]
    assert booking["received_minor"] == "9000" and booking["received_currency"] == "EUR"
    per_currency = {}
    for line in booking["lines"]:
        per_currency[line["currency_code"]] = per_currency.get(
            line["currency_code"], 0
        ) + int(line["amount_minor"])
    assert not any(per_currency.values())
    report = view(book)
    assert report["flows"]["income"]["value"] == "0"
    assert report["flows"]["expense"]["value"] == str(-int(expected))
    assert report["bridge"]["components"]["fees"] == expected
    assert report["bridge"]["components"]["execution"] == "-100"
    assert report["bridge"]["change_minor"] == str(-100 + int(expected))
    assert Decimal(report["bridge"]["calculation_residual"]) == 0
    assert {row["id"] for row in report["accounts"]} == {usd, eur, vnd}
    for row in preview["balances"]:
        assert (
            next(
                item for item in report["accounts"] if item["id"] == row["account_id"]
            )["native_minor"]
            == row["after_minor"]
        )


def test_exchange_archived_replacement_explicit_confirmation_and_rollback(book):
    usd, eur = account(book, "USD"), account(book, "EUR", currency="EUR")
    extra = account(book, "Второй EUR", currency="EUR")
    post(book, "opening", usd, 100000, "2025-01-02")
    post(book, "opening", eur, 10000, "2025-01-02")
    original = exchange(book, usd, eur)
    result(book.put(BASE + f"/ledger/accounts/{eur}/archive", headers=SYNTHETIC))
    path = EVENTS + f"/{original['id']}/correction"
    body = original["command"] | {
        "received_minor": "9100",
        "correction_reason": "Сверка выписки",
    }
    bad_account = book.post(
        path, headers=headers(), json=body | {"related_account_id": extra}
    )
    assert bad_account.status_code == 409
    bad_rate = book.post(
        path, headers=headers(), json=body | {"exchange_rate": "0.999"}
    )
    assert bad_rate.json()["error"] == "exchange_rate_mismatch"
    with book.app.state.engine.connect() as connection:
        assert (
            connection.exec_driver_sql(
                "SELECT count(*) FROM financial_events WHERE reversal_of IS NOT NULL"
            ).scalar_one()
            == 0
        )
    replaced = result(book.post(path, headers=headers(), json=body))
    assert replaced["replacement"]["command"]["related_account_id"] == eur
    result(
        book.post(
            EVENTS + f"/{replaced['replacement']['id']}/reversal",
            headers=headers(),
            json={"correction_reason": "Обратные проводки"},
        )
    )
    accounts = result(book.get(BASE + "/ledger/accounts"))["accounts"]
    assert {a["id"]: a["balance_minor"] for a in accounts if a["id"] in (usd, eur)} == {
        usd: "100000",
        eur: "10000",
    }


def test_exchange_concurrent_retries_produce_one_posting(book):
    usd, eur = account(book, "USD"), account(book, "EUR", currency="EUR")
    body = exchange_request(usd, eur)
    shared = headers()
    gate = Barrier(2)

    def concurrent_post():
        gate.wait(timeout=5)
        return result(book.post(EVENTS, headers=shared, json=body))["id"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        pair = [executor.submit(concurrent_post) for _ in range(2)]
        assert len({work.result(10) for work in pair}) == 1
    with book.app.state.engine.connect() as connection:
        assert len(connection.execute(select(events)).all()) == 1
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_revaluation_cuts_at_flows_and_keeps_native_balances(book):
    uzs = account(book, "UZS", currency="UZS")
    post(book, "opening", uzs, 100000000000, "2025-01-01")
    for day, value in (
        ("2025-01-01", "12500"),
        ("2025-01-03", "13000"),
        ("2025-01-04", "14000"),
    ):
        quote(book, "USD", "UZS", value, day)
    no_moves = view(book, "2025-01-02", "2025-01-03")
    assert no_moves["opening"]["net_worth"]["value"] == "8000000"
    assert no_moves["capital"]["net_worth"]["value"] == "7692308"
    assert no_moves["bridge"]["components"]["revaluation"] == "-307692"
    post(
        book,
        "other_income",
        uzs,
        1300000000,
        "2025-01-03",
        category_code="rent",
        salary_basis="net_only",
    )
    post(book, "expense", uzs, 140000000, "2025-01-04", category_code="food")
    report = view(book, "2025-01-02", "2025-01-04")
    assert report["flows"]["passive"]["value"] == "100000"
    assert report["flows"]["expense"]["value"] == "10000"
    assert report["flows"]["savings_rate"]["value"] == "0.900000000000"
    assert report["bridge"]["components"]["operations"] == "90000"
    assert report["bridge"]["components"]["revaluation"] == "-864286"
    assert report["capital"]["net_worth"]["value"] == "7225714"
    assert abs(Decimal(report["bridge"]["calculation_residual"])) < Decimal("1e-40")


def test_HIST001_quote_revision_and_base_switch_keep_native_records(book):
    eur = account(book, "EUR", currency="EUR")
    usd = account(book, "USD")
    for aid in (usd, eur):
        post(book, "opening", aid, 10000, DAY)
    first = quote(book, "EUR", "USD", "1.1")
    old = view(book, include_inputs=True)
    new = quote(book, "EUR", "USD", "1.2", supersedes_id=first["id"])
    rerun = view(book, known_at=old["known_at"], include_inputs=True)
    assert rerun["capital"] == old["capital"] and rerun["event_ids"] == old["event_ids"]
    assert rerun["quote_ids"] == [first["id"]]
    fresh = view(book)
    assert fresh["quote_ids"] == [new["id"]]
    assert fresh["capital"]["net_worth"]["value"] == "22000"
    budget = BASE + f"/analytics/budgets/{date.today():%Y-%m}/EUR"
    result(book.put(budget, headers=SYNTHETIC, json={"total_minor": "5500"}))
    prior_budget = result(book.get(budget))
    policy(book, base_currency="EUR")
    assert view(book)["capital"]["net_worth"]["value"] == "18333"
    assert result(book.get(budget)) == prior_budget
    policy(book, base_currency="USD")
    assert view(book)["capital"] == fresh["capital"]
    assert {row["native_minor"] for row in view(book)["accounts"]} == {"10000"}


def test_HIST002_same_period_correction_preserves_later_rate_and_backdating_replays(
    book,
):
    eur = account(book, "EUR", currency="EUR")
    post(book, "opening", eur, 10000, DAY)
    january = quote(book, "EUR", "USD", "1.1")
    march = quote(book, "EUR", "USD", "1.3", "2025-03-01")
    known = view(book, "2025-01-01", "2025-03-01", include_inputs=True)
    corrected = quote(book, "EUR", "USD", "1.2", supersedes_id=january["id"])
    assert rate(book, "EUR", "USD")["quotes"][0]["id"] == corrected["id"]
    assert rate(book, "EUR", "USD", "2025-03-01")["quotes"][0]["id"] == march["id"]
    late = post(book, "expense", eur, 1000, "2025-01-04", category_code="food")
    result(
        book.post(
            EVENTS + "?draft=true",
            headers=headers(),
            json={
                "type": "expense",
                "account_id": eur,
                "amount_minor": "2000",
                "effective_date": "2025-01-04",
                "category_code": "food",
            },
        )
    )
    fresh = view(book, "2025-01-01", "2025-03-01", include_inputs=True)
    assert fresh["capital"]["net_worth"]["value"] == "11700"
    assert fresh["flows"]["expense"]["value"] == "1200"
    assert set(fresh["event_ids"]) == {*known["event_ids"], late["id"]}
    prior = view(
        book,
        "2025-01-01",
        "2025-03-01",
        known_at=known["known_at"],
        include_inputs=True,
    )
    assert prior["capital"]["net_worth"]["value"] == "13000"
    assert prior["event_ids"] == known["event_ids"]


def test_uzs_to_usd_uses_both_entered_amounts(book):
    uzs, usd = account(book, "UZS", currency="UZS"), account(book, "USD")
    post(book, "opening", uzs, 1300000000, DAY)
    post(book, "opening", usd, 100, DAY)
    body = exchange_request(
        uzs,
        usd,
        amount_minor="1300000000",
        received_minor="100000",
        exchange_rate="0.000076923076923076",
        fee_minor="0",
    )
    preview = result(
        book.post(BASE + "/ledger/exchange-preview", headers=SYNTHETIC, json=body)
    )
    assert {
        row["currency_code"]: row["after_minor"] for row in preview["balances"]
    } == {
        "UZS": "0",
        "USD": "100100",
    }
    event = result(book.post(EVENTS, headers=headers(), json=body))
    assert event["command"]["amount_minor"] == "1300000000"
    assert event["command"]["received_minor"] == "100000"


def test_zero_declaration_and_archive_are_visible_at_their_knowledge_cutoff(book):
    usd = account(book, "Кошелёк USD")
    today = date.today().isoformat()
    original = view(book, today, today)
    assert original["accounts"][0]["opening_status"] == "unknown"
    response = book.put(
        BASE + f"/ledger/accounts/{usd}/opening-zero",
        headers=SYNTHETIC,
        json={"effective_date": today},
    )
    result(response)
    result(book.put(BASE + f"/ledger/accounts/{usd}/archive", headers=SYNTHETIC))
    current = view(book, today, today)
    assert current["accounts"][0]["opening_status"] == "confirmed_zero"
    assert current["accounts"][0]["archived"]
    restored = view(book, today, today, known_at=original["known_at"])
    assert restored["accounts"] == original["accounts"]


def test_reserve_provider_uses_its_own_snapshot(book):
    policy(book, allow_downloads=True)
    payload = QuoteDownload(provider="cbr", on=date.fromisoformat(DAY))
    xml = (
        '<ValCurs Date="03.01.2025">'
        "<Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Value>100,00</Value></Valute>"
        "<Valute><CharCode>THB</CharCode><Nominal>10</Nominal><Value>30,00</Value></Valute></ValCurs>"
    )
    with book.app.state.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    assert (
        fx_providers.import_day(book.app.state.engine, payload, lambda _: xml.encode())[
            "saved"
        ]
        == 2
    )
    fallback = rate(book, "THB", "USD")
    assert fallback["rate"] == "0.03"
    assert fallback["origin"] == "reserve"
    assert {row["source_id"] for row in fallback["quotes"]} == {"cbr"}
    assert {row["quality"] for row in fallback["quotes"]} == {"source_validated"}


def test_large_negative_and_nonrepresentable_rates(book):
    wallet = account(book, "VND", currency="VND")
    post(book, "opening", wallet, -9007199254740995, DAY)
    quote(book, "VND", "USD", "0.000040001")
    data = view(book)
    assert data["capital"]["assets"]["value"] == "0"
    assert data["capital"]["liabilities"]["value"] == "36029697738889"
    assert data["accounts"][0]["native_minor"] == "-9007199254740995"
    for invalid in ["0", "-1", "0.0000000000000000001", "9" * 39]:
        bad = book.post(
            FX + "/quotes",
            headers=SYNTHETIC,
            json={
                "from_currency": "USD",
                "to_currency": "EUR",
                "rate_date": DAY,
                "rate": invalid,
                "manual_reason": "Проверка",
                "source_label": "Синтетика",
            },
        )
        assert bad.status_code == 422

    quote(book, "VND", "USD", "1" + "0" * 37, "2025-01-04")
    overflow = book.get(
        FX + "/valuation",
        params={"period": "custom", "start": DAY, "end": "2025-01-04"},
    )
    assert (
        overflow.status_code == 422
        and overflow.json()["error"] == "fx_valuation_precision"
    )


def test_estimated_ratios_keep_staleness_and_format_large_exact_integer_parts(book):
    eur, usd = account(book, "EUR", currency="EUR"), account(book, "USD")
    policy(book, max_age_days=0)
    quote(book, "EUR", "USD", "1" + "0" * 37)
    post(book, "salary", usd, 1, "2025-01-04")
    post(book, "expense", eur, 100, "2025-01-04", category_code="food")
    savings = view(book, DAY, "2025-01-04")["flows"]["savings_rate"]
    assert savings == {
        "value": str(1 - 100 * 10**37) + ".000000000000",
        "status": "stale",
        "reason": ["stale_fx"],
        "known_subtotal": None,
    }


def test_provider_contracts_opt_in_cached_and_no_future_quotes(book):
    payload = QuoteDownload(on=date.fromisoformat(DAY))
    downloaded = []
    content = [
        {"Ccy": code, "Rate": value, "Date": "03.01.2025", "Nominal": unit}
        for (code, value, unit) in [
            ("USD", "12000", 1),
            ("EUR", "13200", 1),
            ("VND", "4.80", 10),
            ("RUB", "100", 1),
            ("THB", "330", 1),
        ]
    ]

    def sample(url):
        downloaded.append(url)
        return json.dumps(content).encode()

    engine = book.app.state.engine
    with pytest.raises(ledger.LedgerError, match="fx_downloads_disabled"):
        fx_providers.import_day(engine, payload, sample)
    assert downloaded == []
    policy(book, allow_downloads=True)
    assert fx_providers.import_day(engine, payload, sample)["saved"] == 5
    assert fx_providers.import_day(engine, payload, sample)["cached"]
    assert downloaded == [f"https://cbu.uz/en/arkhiv-kursov-valyut/json/all/{DAY}/"]
    assert rate(book, "VND", "USD")["rate"] == "0.00004"
    with pytest.raises(ledger.LedgerError, match="fx_download_rate_limit"):
        fx_providers.import_day(
            engine, payload.model_copy(update={"refresh": True}), sample
        )
    alternate = QuoteDownload(provider="cbr", on=date.fromisoformat(DAY))
    future = (date.fromisoformat(DAY) + timedelta(days=1)).strftime("%d.%m.%Y")
    xml = f'<ValCurs Date="{future}"><Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Value>97,1</Value></Valute></ValCurs>'
    with pytest.raises(ledger.LedgerError, match="fx_provider_invalid"):
        fx_providers.import_day(engine, alternate, lambda _: xml.encode())
    assert fx_providers.cbr_rows(xml.encode())[0].rate == "97.1"
    with engine.connect() as connection:
        assert len(connection.execute(select(observations)).all()) == 5


def test_provider_cross_uses_one_response_and_keeps_old_versions(book, monkeypatch):
    policy(book, allow_downloads=True)
    engine = book.app.state.engine
    on = date.fromisoformat(DAY)
    payload = QuoteDownload(on=on)

    def download(rows, timestamp, refresh=False):
        monkeypatch.setattr(fx_providers, "now", lambda: timestamp)
        public = json.dumps(
            [
                {"Ccy": code, "Rate": value, "Date": "03.01.2025", "Nominal": nominal}
                for code, value, nominal in rows
            ]
        ).encode()
        request = payload.model_copy(update={"refresh": refresh})
        return fx_providers.import_day(engine, request, lambda _: public)

    first = [("USD", "100", 1), ("EUR", "120", 1)]
    partial = [("EUR", "150", 1)]
    amended = [("USD", "100", 1), ("EUR", "150", 1)]
    assert download(first, "2025-01-03T12:00:00+00:00")["saved"] == 2
    assert download(partial, "2025-01-03T12:01:00+00:00", refresh=True)["saved"] == 1
    old_cross = rate(book, "EUR", "USD")
    assert old_cross["rate"] == "1.2"
    assert download(amended, "2025-01-03T12:02:00+00:00", refresh=True)["saved"] == 2
    new_cross = rate(book, "EUR", "USD")
    assert new_cross["rate"] == "1.5"
    assert (
        new_cross["quotes"][0]["payload_hash"] == new_cross["quotes"][1]["payload_hash"]
    )
    assert download(amended, "2025-01-03T12:03:00+00:00", refresh=True)["saved"] == 0
    assert rate(book, "EUR", "USD")["quotes"] == new_cross["quotes"]
    with engine.connect() as db:
        assert (
            db.exec_driver_sql(
                "SELECT count(*) FROM fx_provider_responses"
            ).scalar_one()
            == 3
        )


def test_bridge_change_reconciles_displayed_capital_at_rounding_boundary(book):
    vnd = account(book, "Небольшой остаток VND", currency="VND")
    post(book, "opening", vnd, 100, "2025-01-02")
    quote(book, "VND", "USD", "0.00004", "2025-01-02")
    quote(book, "VND", "USD", "0.00006")
    data = view(book)
    assert data["opening"]["net_worth"]["value"] == "0"
    assert data["capital"]["net_worth"]["value"] == "1"
    bridge = data["bridge"]
    assert bridge["change_minor"] == "1"
    assert bridge["components"]["revaluation"] == "0"
    assert bridge["rounding_minor"] == "1"
    assert Decimal(bridge["calculation_residual"]) == 0


def test_exchange_correction_preview_includes_restored_accounts(book):
    usd = account(book, "Списание")
    old_eur = account(book, "Прежнее зачисление", currency="EUR")
    new_eur = account(book, "Новое зачисление", currency="EUR")
    fee = account(book, "Прежняя комиссия", currency="VND")
    original = exchange(book, usd, old_eur, fee_account_id=fee, fee_minor="2000")
    body = original["command"] | {
        "related_account_id": new_eur,
        "fee_minor": "0",
        "fee_account_id": None,
        "correction_reason": "Сверка",
        "confirm_account_change": True,
    }
    pending = f"{BASE}/ledger/exchange-preview/{original['id']}"
    preview = result(book.post(pending, headers=SYNTHETIC, json=body))
    assert {b["account_id"]: b["change_minor"] for b in preview["balances"]} == {
        usd: "0",
        old_eur: "-9000",
        new_eur: "9000",
        fee: "2000",
    }
    result(
        book.post(
            EVENTS + f"/{original['id']}/correction", headers=headers(), json=body
        )
    )
    assert book.post(pending, headers=SYNTHETIC, json=body).status_code == 409


def test_consolidated_flow_filters_keep_capital_and_scope_expense(book):
    usd = account(book, "USD")
    eur = account(book, "EUR", currency="EUR")
    post(book, "opening", usd, 10000, DAY)
    post(book, "opening", eur, 10000, DAY)
    post(book, "expense", usd, 200, DAY, category_code="food")
    post(book, "expense", eur, 100, DAY, category_code="food")
    post(book, "expense", eur, 500, DAY, category_code="housing")
    quote(book, "EUR", "USD", "1.2")
    full = view(book)
    scoped = view(book, source_currency="EUR", category="food", kind="expense")
    assert full["flows"]["expense"]["value"] == "920"
    assert scoped["flows"]["expense"]["value"] == "120"
    assert scoped["capital"] == full["capital"]
    assert scoped["bridge"] == full["bridge"]


def test_missing_expense_quote_leaves_supported_income_complete(book):
    usd = account(book, "USD")
    eur = account(book, "EUR", currency="EUR")
    post(book, "salary", usd, 10000, DAY)
    post(book, "expense", eur, 500, DAY, category_code="food")
    data = view(book)
    assert data["flows"]["income"]["value"] == "10000"
    assert data["flows"]["active_income"]["value"] == "10000"
    assert data["flows"]["expense"]["value"] is None
    assert data["flows"]["savings_rate"]["value"] is None
