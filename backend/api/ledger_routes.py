from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Request
from sqlalchemy.engine import Engine

from backend.api.ledger_schemas import (
    Account,
    AccountId,
    AccountSnapshot,
    CalendarDate,
    Correction,
    CorrectionInput,
    CreateAccount,
    EventDetail,
    EventInput,
    EventSummary,
    ExchangePreview,
    HistoryKind,
    OpeningZeroInput,
    ReferenceData,
    ReversalInput,
)
from backend.services import ledger
from backend.services.money import MAX_MINOR

router = APIRouter(prefix="/ledger", tags=["ledger"])


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def synthetic_only(
    data_mode: Annotated[Literal["synthetic"], Header(alias="X-Capital-Atlas-Data")],
) -> None:
    """Require affirmative selection of the only available mode."""


LocalEngine = Annotated[Engine, Depends(get_engine)]
Synthetic = Depends(synthetic_only)
EventId = Annotated[int, Path(gt=0, le=MAX_MINOR)]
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


@router.put(
    "/accounts/{account_id}/opening-zero",
    response_model=Account,
    dependencies=[Synthetic],
)
def confirm_zero(account_id: AccountId, payload: OpeningZeroInput, engine: LocalEngine):
    return ledger.confirm_opening_zero(engine, account_id, payload.effective_date)


@router.post(
    "/exchange-preview", response_model=ExchangePreview, dependencies=[Synthetic]
)
def exchange_preview(payload: EventInput, engine: LocalEngine):
    return ledger.preview_exchange(engine, payload)


@router.post(
    "/exchange-preview/{event_id}",
    response_model=ExchangePreview,
    dependencies=[Synthetic],
)
def exchange_correction_preview(
    payload: CorrectionInput, event_id: EventId, engine: LocalEngine
):
    replacement = EventInput.model_validate(
        payload.model_dump(exclude={"correction_reason", "confirm_account_change"})
    )
    return ledger.preview_exchange(
        engine, replacement, event_id, payload.confirm_account_change
    )


@router.get("/events", response_model=list[EventSummary])
def events(
    engine: LocalEngine,
    account_id: AccountId | None = None,
    start: CalendarDate | None = None,
    end_exclusive: CalendarDate | None = None,
    type: HistoryKind | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_MINOR)] = 0,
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
def event(event_id: EventId, engine: LocalEngine):
    return ledger.read_event(engine, event_id)


@router.post("/events", response_model=EventDetail, dependencies=[Synthetic])
def create_event(
    payload: EventInput, engine: LocalEngine, key: RequestKey, draft: bool = False
):
    return ledger.create_event(engine, payload, key, draft)


@router.put(
    "/events/{event_id}/post", response_model=EventDetail, dependencies=[Synthetic]
)
def post_event(event_id: EventId, engine: LocalEngine):
    return ledger.post_event(engine, event_id)


@router.post(
    "/events/{event_id}/reversal", response_model=EventDetail, dependencies=[Synthetic]
)
def reverse(
    event_id: EventId, payload: ReversalInput, engine: LocalEngine, key: RequestKey
):
    return ledger.reverse(engine, event_id, key, reason=payload.correction_reason)


@router.post(
    "/events/{event_id}/correction", response_model=Correction, dependencies=[Synthetic]
)
def correct(
    event_id: EventId, payload: CorrectionInput, engine: LocalEngine, key: RequestKey
):
    replacement = EventInput.model_validate(
        payload.model_dump(exclude={"correction_reason", "confirm_account_change"})
    )
    return ledger.correct(
        engine,
        event_id,
        replacement,
        key,
        reason=payload.correction_reason,
        confirm_account_change=payload.confirm_account_change,
    )
