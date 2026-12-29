"""Database configuration shared by migrations and future repositories."""

import os
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url


def database_url(value: str | None = None) -> URL:
    raw = value if value is not None else os.environ.get("DATABASE_URL")
    if not raw:
        raise RuntimeError("DATABASE_URL is required")
    url = make_url(raw)
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise ValueError("Only PostgreSQL with psycopg is supported")
    return url.set(drivername="postgresql+psycopg")


def make_engine(value: str | None = None) -> Engine:
    return create_engine(
        database_url(value), pool_pre_ping=True, hide_parameters=True,
        pool_size=5, max_overflow=5, pool_timeout=5,
        connect_args={"connect_timeout": 3},
    )


_lock = Lock()
_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    url = database_url()
    with _lock:
        if _engine is None or _engine.url != url:
            if _engine is not None:
                _engine.dispose()
                _engine = None
            _engine = make_engine()
        return _engine


def close_engines() -> None:
    global _engine
    with _lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None
