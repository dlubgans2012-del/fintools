from fastapi import APIRouter, Request

from backend.api.analytics_routes import router as analytics_router
from backend.api.fx_routes import router as fx_router
from backend.api.ledger_routes import router as ledger_router
from backend.api.schemas import Dashboard, Period, Preferences, PreferencesUpdate
from backend.services.dashboard import get_dashboard
from backend.storage.preferences import (
    read_preferences,
    reset_preferences,
    update_preferences,
)

router = APIRouter(prefix="/api/v1")
router.include_router(ledger_router)
router.include_router(analytics_router)
router.include_router(fx_router)


@router.get("/health")
def health(request: Request) -> dict[str, str]:
    read_preferences(request.app.state.engine)
    return {"status": "ok"}


@router.get("/dashboard", response_model=Dashboard)
def dashboard(period: Period = "1y") -> Dashboard:
    return get_dashboard(period)


@router.get("/settings", response_model=Preferences)
def settings(request: Request) -> Preferences:
    return read_preferences(request.app.state.engine)


@router.patch("/settings", response_model=Preferences)
def patch_settings(request: Request, patch: PreferencesUpdate) -> Preferences:
    return update_preferences(request.app.state.engine, patch)


@router.put("/settings/reset", response_model=Preferences)
def reset_settings(request: Request) -> Preferences:
    return reset_preferences(request.app.state.engine)
