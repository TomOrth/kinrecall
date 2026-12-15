from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import db
from app.config import Settings
from app.schemas import HealthResponse

ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the KinRecall API application."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize(settings.database_path)
        yield

    app = FastAPI(title="KinRecall API", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse)
    def health(request: Request):
        current = request.app.state.settings
        if db.check(current.database_path):
            return HealthResponse(status="ok", database="ok")
        return JSONResponse(
            status_code=503,
            content=HealthResponse(status="degraded", database="error").model_dump(),
        )

    return app


app = create_app()
