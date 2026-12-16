"""The KinRecall API application.

This module is the composition root: settings, lifespan, CORS, the shared
error handler and the routers. Every route lives in `app.routers`, and every
provider in `app.deps`.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.errors import ApiError
from app.extraction.model import build_extractor
from app.routers import ROUTERS
from app.schemas import ErrorResponse
from app.storage import db


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the KinRecall API application."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Create the database and extractor on startup, and close the extractor."""
        await run_in_threadpool(db.initialize, settings.database_path)
        extractor = build_extractor(settings)
        app.state.extractor = extractor
        yield
        extractor.close()

    app = FastAPI(title="KinRecall API", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ApiError)
    def api_error(_: Request, error: ApiError) -> JSONResponse:
        """One envelope for every refusal: a stable code and one sentence."""
        return JSONResponse(
            status_code=error.status_code,
            content=ErrorResponse(code=error.code, detail=error.detail).model_dump(),
        )

    for router in ROUTERS:
        app.include_router(router)

    return app


app = create_app()
