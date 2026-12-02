from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from backend.api.fx_schemas import (
    DownloadResult,
    Policy,
    PolicyInput,
    Quote,
    QuoteDownload,
    QuoteInput,
    QuoteQuery,
    RateQuery,
    ResolvedRate,
    ValuationQuery,
    ValuationResponse,
)
from backend.api.ledger_routes import LocalEngine, Synthetic
from backend.services import fx, fx_providers, ledger, valuation
from backend.storage.fx import sources

router = APIRouter(prefix="/fx", tags=["currencies"])


@router.get("/settings", response_model=Policy)
def settings(engine: LocalEngine):
    with engine.connect() as connection:
        return fx.read_policy(connection)


@router.put("/settings", response_model=Policy, dependencies=[Synthetic])
def save_settings(payload: PolicyInput, engine: LocalEngine):
    return fx.save_policy(engine, payload)


@router.get("/sources")
def public_sources(engine: LocalEngine):
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                select(sources).order_by(sources.c.id)
            ).mappings()
        ]


@router.get("/quotes", response_model=list[Quote])
def quotes(query: Annotated[QuoteQuery, Query()], engine: LocalEngine):
    return fx.list_quotes(engine, query)


@router.post("/quotes", response_model=Quote, status_code=201, dependencies=[Synthetic])
def add_quote(payload: QuoteInput, engine: LocalEngine):
    return fx.add_manual(engine, payload)


@router.post("/downloads", response_model=DownloadResult, dependencies=[Synthetic])
def download(payload: QuoteDownload, engine: LocalEngine):
    return fx_providers.import_day(engine, payload)


@router.get("/rate", response_model=ResolvedRate)
def rate(query: Annotated[RateQuery, Query()], engine: LocalEngine):
    if query.on > date.today():
        raise ledger.LedgerError("future_fx_rate")
    cutoff = fx.timestamp(query.known_at)
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        for code in (query.from_currency, query.to_currency):
            ledger.currency_record(connection, code)
        book = fx.RateBook(
            connection, fx.read_policy(connection, cutoff), query.on, cutoff, query.mode
        )
        return book.resolve(query.from_currency, query.to_currency, query.on).view()


@router.get("/valuation", response_model=ValuationResponse)
def report(query: Annotated[ValuationQuery, Query()], engine: LocalEngine):
    return valuation.report(engine, query)
