import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.staticfiles import StaticFiles

from backend.api.routes import router
from backend.config import ROOT, Config
from backend.services.ledger import LedgerError
from backend.services.money import MoneyError
from backend.storage.database import make_engine, migrate
from backend.storage.preferences import InvalidStoredPreferences

logger = logging.getLogger(__name__)


def create_app(
    config: Config | None = None, frontend_dir: Path | None = None
) -> FastAPI:
    local_config = config or Config()
    frontend = frontend_dir if frontend_dir is not None else ROOT / "frontend" / "dist"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(local_config)
        try:
            migrate(engine)
            app.state.engine = engine
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="Capital Atlas",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"]
    )
    app.include_router(router)

    @app.middleware("http")
    async def prevent_financial_caching(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path == "/api/v1/ledger" or path.startswith(
            ("/api/v1/ledger/", "/api/v1/analytics/", "/api/v1/fx/")
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "invalid_input",
                "fields": [
                    {"path": list(entry["loc"]), "type": entry["type"]}
                    for entry in error.errors()
                ],
            },
        )

    @app.exception_handler(InvalidStoredPreferences)
    async def invalid_settings(
        _: Request, error: InvalidStoredPreferences
    ) -> JSONResponse:
        logger.warning(
            "Local settings need an explicit reset (%s)", type(error).__name__
        )
        return JSONResponse(status_code=503, content={"error": "settings_invalid"})

    @app.exception_handler(LedgerError)
    async def ledger_error(_: Request, error: LedgerError) -> JSONResponse:
        return JSONResponse(status_code=error.status, content={"error": error.code})

    @app.exception_handler(MoneyError)
    async def money_error(_: Request, error: MoneyError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": str(error)})

    @app.exception_handler(SQLAlchemyError)
    async def storage_error(_: Request, error: SQLAlchemyError) -> JSONResponse:
        logger.error("Local storage request failed (%s)", type(error).__name__)
        return JSONResponse(status_code=503, content={"error": "storage_unavailable"})

    index = frontend / "index.html"
    if index.is_file():
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path == "api" or path.startswith("api/") or "." in path:
                raise HTTPException(status_code=404)
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
