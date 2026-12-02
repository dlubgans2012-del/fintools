"""Opt-in public reference rates. Requests contain only a calendar date."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree.ElementTree import ParseError, fromstring

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from backend.services import fx
from backend.services.ledger import LedgerError, now
from backend.services.money import MoneyError
from backend.storage.database import immediate_transaction
from backend.storage.fx import downloads, provider_responses
from backend.storage.ledger import currencies

MAX_DOWNLOAD_BYTES = 2_000_000
MIN_REQUEST_INTERVAL = timedelta(seconds=5)
PENDING_TTL = timedelta(seconds=30)


@dataclass(frozen=True)
class Observation:
    code: str
    nominal: str
    rate: str
    on: date


def cbu_rows(content):
    rows = json.loads(content)
    if not isinstance(rows, list):
        raise TypeError("Expected a CBU snapshot")
    return [
        Observation(
            row["Ccy"],
            str(row["Nominal"]),
            row["Rate"],
            datetime.strptime(row["Date"], "%d.%m.%Y").date(),
        )
        for row in rows
    ]


def cbr_rows(content):
    markup = content.replace(b"\0", b"").upper()
    if b"<!DOCTYPE" in markup or b"<!ENTITY" in markup:
        raise ValueError("Unsupported XML document type")
    root = fromstring(content)
    if root.tag != "ValCurs":
        raise ValueError("Expected a CBR snapshot")
    day = datetime.strptime(root.attrib["Date"], "%d.%m.%Y").date()
    return [
        Observation(
            row.findtext("CharCode"),
            row.findtext("Nominal"),
            row.findtext("Value").replace(",", "."),
            day,
        )
        for row in root.findall("Valute")
    ]


@dataclass(frozen=True)
class Provider:
    name: str
    anchor: str
    dataset: str
    timezone: str
    url: Callable
    parse: Callable


PROVIDERS = {
    "cbu": Provider(
        "ЦБ Узбекистана",
        "UZS",
        "daily-official",
        "Asia/Tashkent",
        lambda day: f"https://cbu.uz/en/arkhiv-kursov-valyut/json/all/{day:%Y-%m-%d}/",
        cbu_rows,
    ),
    "cbr": Provider(
        "Банк России",
        "RUB",
        "daily-official",
        "Europe/Moscow",
        lambda day: f"https://www.cbr.ru/scripts/XML_daily.asp?date_req={day:%d/%m/%Y}",
        cbr_rows,
    ),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(public_url):
    opener = build_opener(NoRedirect())
    for attempt in range(2):
        try:
            with opener.open(
                Request(public_url, headers={"User-Agent": "CapitalAtlas/1.0"}),
                timeout=7,
            ) as response:
                content = response.read(MAX_DOWNLOAD_BYTES + 1)
                if len(content) > MAX_DOWNLOAD_BYTES:
                    raise LedgerError("fx_provider_invalid", 502)
                return content
        except HTTPError as error:
            retryable = error.code in (500, 502, 503, 504) or (
                error.code == 429
                and (error.headers is None or error.headers.get("Retry-After") is None)
            )
            if not retryable:
                break
        except (URLError, TimeoutError, OSError):
            pass
        if not attempt:
            sleep(1)
    raise LedgerError("fx_provider_unavailable", 502)


def import_day(engine, payload, transport=None):
    if payload.on > date.today():
        raise LedgerError("future_fx_rate")
    with immediate_transaction(engine) as connection:
        policy = fx.read_policy(connection)
        if not policy.allow_downloads:
            raise LedgerError("fx_downloads_disabled", 403)
        source = payload.provider or policy.provider
        provider = PROVIDERS[source]
        existing = (
            connection.execute(
                select(downloads).where(
                    downloads.c.source_id == source,
                    downloads.c.requested_date == payload.on,
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing and existing.completed_at and not payload.refresh:
            return {
                "source_id": source,
                "requested_date": payload.on,
                "cached": True,
                "saved": 0,
            }
        started = now()
        latest = connection.scalar(
            select(downloads.c.started_at)
            .where(downloads.c.source_id == source)
            .order_by(downloads.c.started_at.desc())
            .limit(1)
        )
        current = datetime.fromisoformat(started)
        if (
            latest and current - datetime.fromisoformat(latest) < MIN_REQUEST_INTERVAL
        ) or (
            existing
            and not existing.completed_at
            and current - datetime.fromisoformat(existing.started_at) < PENDING_TTL
        ):
            raise LedgerError("fx_download_rate_limit", 429)
        connection.execute(
            insert(downloads)
            .values(source_id=source, requested_date=payload.on, started_at=started)
            .on_conflict_do_update(
                index_elements=[downloads.c.source_id, downloads.c.requested_date],
                set_={"started_at": started, "completed_at": None},
            )
        )
    saved = 0
    try:
        content = (transport or fetch)(provider.url(payload.on))
        if len(content) > MAX_DOWNLOAD_BYTES:
            raise LedgerError("fx_provider_invalid", 502)
        rows = provider.parse(content)
        retrieved = now()
        digest = hashlib.sha256(content).hexdigest()
        with immediate_transaction(engine) as connection:
            if not fx.read_policy(connection).allow_downloads:
                raise LedgerError("fx_downloads_disabled", 403)
            supported = set(connection.scalars(select(currencies.c.code)))
            selected = [
                row
                for row in rows
                if row.code in supported and row.code != provider.anchor
            ]
            if (
                not selected
                or any(row.on > payload.on for row in selected)
                or len({row.code for row in selected}) != len(selected)
            ):
                raise LedgerError("fx_provider_invalid", 502)
            connection.execute(
                insert(provider_responses)
                .values(
                    source_id=source,
                    payload_hash=digest,
                    body=content,
                    first_retrieved_at=retrieved,
                    adapter_version="1",
                )
                .on_conflict_do_nothing()
            )
            for row in selected:
                result = fx.record_quote(
                    connection,
                    source_id=source,
                    dataset_key=provider.dataset,
                    from_currency=row.code,
                    to_currency=provider.anchor,
                    rate_date=row.on,
                    source_rate=row.rate,
                    source_unit=row.nominal,
                    source_label=provider.name,
                    source_timezone=provider.timezone,
                    quote_type="reference",
                    retrieved_at=retrieved,
                    raw_hash=digest,
                )
                saved += result.retrieved_at == retrieved
            connection.execute(
                downloads.update()
                .where(
                    downloads.c.source_id == source,
                    downloads.c.requested_date == payload.on,
                    downloads.c.started_at == started,
                )
                .values(completed_at=now())
            )
    except LedgerError as error:
        if error.code in (
            "fx_downloads_disabled",
            "fx_provider_unavailable",
            "fx_provider_invalid",
        ):
            raise
        raise LedgerError("fx_provider_invalid", 502) from None
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        ParseError,
        MoneyError,
    ):
        raise LedgerError("fx_provider_invalid", 502) from None
    return {
        "source_id": source,
        "requested_date": payload.on,
        "cached": False,
        "saved": saved,
    }
