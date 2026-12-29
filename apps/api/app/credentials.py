"""Separate local administrator and project ingestion credentials."""

import hashlib
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import make_engine
from app.db_errors import log_database_error
from app.models import APIKey, Project

PROJECT_PATTERN = re.compile(r"am_pk_[A-Za-z0-9_-]{43}")
ADMIN_PATTERN = re.compile(r"am_admin_[A-Za-z0-9_-]{43}")
admin_bearer = HTTPBearer(auto_error=False, scheme_name="AdminBearer")
project_bearer = HTTPBearer(auto_error=False, scheme_name="ProjectBearer")


def generate_project_key() -> str:
    return "am_pk_" + secrets.token_urlsafe(32)


def hash_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def unauthorized() -> HTTPException:
    return HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})


def require_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(admin_bearer)],
) -> None:
    expected = os.environ.get("AGENTMETER_ADMIN_TOKEN", "")
    if not ADMIN_PATTERN.fullmatch(expected):
        raise HTTPException(503, "Administrator access is not configured")
    token = credentials.credentials if credentials else ""
    if not ADMIN_PATTERN.fullmatch(token) or not secrets.compare_digest(token, expected):
        raise unauthorized()


def get_session():
    # Small local MVP: create one engine per request; dispose after use.
    # A lifespan-managed shared pool is a future performance optimization.
    try:
        engine = make_engine()
    except (RuntimeError, ValueError, SQLAlchemyError) as error:
        log_database_error("engine_configuration", error)
        raise HTTPException(503, "Database unavailable") from None
    try:
        with Session(engine, expire_on_commit=False) as session:
            try:
                yield session
            except SQLAlchemyError as error:
                log_database_error("request_transaction", error)
                try:
                    session.rollback()
                except SQLAlchemyError as rollback_error:
                    log_database_error("rollback", rollback_error)
                raise HTTPException(503, "Database unavailable") from None
    finally:
        engine.dispose()


DB = Annotated[Session, Depends(get_session)]
Admin = Annotated[None, Depends(require_admin)]


@dataclass(frozen=True)
class ProjectPrincipal:
    project_id: UUID
    key_id: UUID


def require_project(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(project_bearer)],
    session: DB,
) -> ProjectPrincipal:
    token = credentials.credentials if credentials else ""
    if not PROJECT_PATTERN.fullmatch(token):
        raise unauthorized()
    row = session.scalar(select(APIKey).where(
        APIKey.key_hash == hash_key(token), APIKey.revoked_at.is_(None)
    ))
    if row is None:
        raise unauthorized()
    return ProjectPrincipal(project_id=row.project_id, key_id=row.id)


ProjectAuth = Annotated[ProjectPrincipal, Depends(require_project)]


def issue_key(session: Session, project_id: UUID) -> tuple[APIKey, str]:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    token = generate_project_key()
    row = APIKey(project_id=project_id, key_hash=hash_key(token))
    session.add(row)
    session.commit()
    return row, token


def revoke_key(session: Session, project_id: UUID, key_id: UUID) -> datetime:
    # Single atomic update makes repeated revocation idempotent.
    revoked_at = session.scalar(
        update(APIKey)
        .where(APIKey.id == key_id, APIKey.project_id == project_id)
        .values(revoked_at=func.coalesce(APIKey.revoked_at, func.now()))
        .returning(APIKey.revoked_at)
    )
    if revoked_at is None:
        raise HTTPException(404, "Key not found")
    session.commit()
    return revoked_at
