from fastapi import APIRouter, Request
from sqlalchemy import text

from backend.api.schemas import Dashboard, Period, Preferences, PreferencesUpdate
from backend.services.dashboard import get_dashboard
from backend.storage.preferences import read_preferences, update_preferences

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health(request: Request) -> dict[str, str]:
    with request.app.state.engine.connect() as connection:
        connection.execute(text("SELECT id FROM preferences WHERE id = 1")).scalar_one()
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
