"""FastAPI factory; importing this module never creates a production database."""

from contextlib import asynccontextmanager
import sqlite3

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.app.api.accounts import router
from backend.app.api.evidence import router as evidence_router
from backend.app.api.conversations import router as conversation_router
from backend.app.api.observability import router as observability_router
from backend.app.core.config import Settings, load_settings
from backend.app.persistence.accounts import Accounts
from backend.app.persistence.conversations import Conversations
from backend.app.persistence.database import Database, DatabaseUnavailableError
from backend.app.schemas.accounts import Health


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    accounts = Accounts(Database(settings.sqlite_path))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        accounts.initialize()
        app.state.accounts = accounts
        app.state.settings = settings
        app.state.conversations = Conversations(accounts.database)
        app.state.conversations.initialize()
        yield

    app = FastAPI(title="Manufacturing assistant", lifespan=lifespan)
    app.include_router(router)
    app.include_router(evidence_router)
    app.include_router(conversation_router)
    app.include_router(observability_router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Pydantic normally echoes invalid input. Never reflect a password in
        # validation responses, even when the supplied password is malformed.
        errors = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.middleware("http")
    async def prevent_credential_response_caching(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(DatabaseUnavailableError)
    async def database_unavailable(request: Request, exc: DatabaseUnavailableError):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(sqlite3.Error)
    async def storage_failure(request: Request, exc: sqlite3.Error):
        return JSONResponse(status_code=503, content={"detail": "Local storage is unavailable. Retry or ask the administrator to check the database."})

    @app.get("/health", response_model=Health)
    def health():
        return Health()

    return app
