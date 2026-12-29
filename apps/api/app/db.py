"""Database configuration shared by migrations and future repositories."""

import os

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
    return create_engine(database_url(value), pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 3})
