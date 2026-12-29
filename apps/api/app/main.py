import os

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.project_routes import router

app = FastAPI(title="AgentMeter API", version="0.1.0")
app.include_router(router)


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
