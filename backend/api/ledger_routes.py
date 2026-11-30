from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.engine import Engine

from backend.api.ledger_schemas import (
    Account,
    AccountId,
    AccountSnapshot,
    CalendarDate,
    Correction,
    CreateAccount,
    EventDetail,
    EventInput,
    EventSummary,
    HistoryKind,
    ReferenceData,
)
from backend.services import ledger

router = APIRouter(prefix="/ledger", tags=["ledger"])


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def synthetic_only(
    data_mode: Annotated[Literal["synthetic"], Header(alias="X-Capital-Atlas-Data")],
) -> None:
    """Require affirmative selection of the only available mode."""


LocalEngine = Annotated[Engine, Depends(get_engine)]
Synthetic = Depends(synthetic_only)
RequestKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]


@router.get("/reference", response_model=ReferenceData)
def reference(engine: LocalEngine):
    return ledger.reference_data(engine)


@router.get("/accounts", response_model=AccountSnapshot)
def accounts(engine: LocalEngine, as_of: CalendarDate | None = None):
    return ledger.account_snapshot(engine, as_of or date.today())


@router.post("/accounts", response_model=Account, dependencies=[Synthetic])
def create_account(payload: CreateAccount, engine: LocalEngine, key: RequestKey):
    return ledger.create_account(engine, payload, key)


@router.put(
    "/accounts/{account_id}/archive", response_model=Account, dependencies=[Synthetic]
)
def archive_account(account_id: AccountId, engine: LocalEngine):
    return ledger.archive_account(engine, account_id)


@router.get("/events", response_model=list[EventSummary])
def events(
    engine: LocalEngine,
    account_id: AccountId | None = None,
    start: CalendarDate | None = None,
    end_exclusive: CalendarDate | None = None,
    type: HistoryKind | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return ledger.event_history(
        engine,
        account_id=account_id,
        start=start,
        end_exclusive=end_exclusive,
        kind=type,
        limit=limit,
        offset=offset,
    )


@router.get("/events/{event_id}", response_model=EventDetail)
def event(event_id: int, engine: LocalEngine):
    return ledger.read_event(engine, event_id)


@router.post("/events", response_model=EventDetail, dependencies=[Synthetic])
def create_event(
    payload: EventInput, engine: LocalEngine, key: RequestKey, draft: bool = False
):
    return ledger.create_event(engine, payload, key, draft)


@router.put(
    "/events/{event_id}/post", response_model=EventDetail, dependencies=[Synthetic]
)
def post_event(event_id: int, engine: LocalEngine):
    return ledger.post_event(engine, event_id)


@router.post(
    "/events/{event_id}/reversal", response_model=EventDetail, dependencies=[Synthetic]
)
def reverse(event_id: int, engine: LocalEngine, key: RequestKey):
    return ledger.reverse(engine, event_id, key)


@router.post(
    "/events/{event_id}/correction", response_model=Correction, dependencies=[Synthetic]
)
def correct(event_id: int, payload: EventInput, engine: LocalEngine, key: RequestKey):
    return ledger.correct(engine, event_id, payload, key)
