import os

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.project_routes import router
from app.analytics_routes import router as analytics_router
from app.pricing_routes import router as pricing_router
from app.event_routes import router as event_router
from app.request_limits import IngestionBodyLimit
from app.db import close_engines
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        close_engines()

app = FastAPI(title="AgentMeter API", version="0.1.0", lifespan=lifespan)
app.include_router(router)
app.include_router(event_router)
app.include_router(pricing_router)
app.include_router(analytics_router)
app.add_middleware(IngestionBodyLimit)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    # Validation errors may contain submitted secrets, including unknown field names.
    return JSONResponse({"detail": "Invalid request schema"}, status_code=422)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness is independent of downstream services."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> JSONResponse:
    """Readiness checks the configured database without exposing credentials."""
    url = os.getenv("DATABASE_URL")
    if not url:
        return JSONResponse({"status": "not_ready"}, status_code=503)
    try:
        with psycopg.connect(url, connect_timeout=2) as connection:
            connection.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"status": "not_ready"}, status_code=503)
    return JSONResponse({"status": "ready"})
