"""Local admin management and project identity verification API."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, StringConstraints
from typing import Annotated

from sqlalchemy import select

from app.credentials import Admin, DB, ProjectAuth, issue_key, revoke_key
from app.models import Project

router = APIRouter(prefix="/api/v1")


class ProjectCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ProjectInfo(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class KeyIssued(BaseModel):
    id: UUID
    project_id: UUID
    api_key: str
    created_at: datetime


class KeyRevoked(BaseModel):
    id: UUID
    revoked_at: datetime


class Identity(BaseModel):
    project_id: UUID
    key_id: UUID


@router.post("/projects", status_code=201, response_model=ProjectInfo)
def create_project(body: ProjectCreate, admin: Admin, session: DB):
    project = Project(name=body.name)
    session.add(project)
    session.commit()
    return ProjectInfo(id=project.id, name=project.name, created_at=project.created_at)


@router.get("/projects", response_model=list[ProjectInfo])
def list_projects(admin: Admin, session: DB):
    rows = session.scalars(select(Project).order_by(Project.created_at, Project.id).limit(100))
    return [ProjectInfo(id=p.id, name=p.name, created_at=p.created_at) for p in rows]


@router.post("/projects/{project_id}/keys", status_code=201, response_model=KeyIssued)
def create_key(project_id: UUID, response: Response, admin: Admin, session: DB):
    row, token = issue_key(session, project_id)
    response.headers["Cache-Control"] = "no-store"
    return KeyIssued(id=row.id, project_id=row.project_id, api_key=token,
                     created_at=row.created_at)


@router.delete("/projects/{project_id}/keys/{key_id}", response_model=KeyRevoked)
def revoke(project_id: UUID, key_id: UUID, admin: Admin, session: DB):
    return KeyRevoked(id=key_id, revoked_at=revoke_key(session, project_id, key_id))


@router.get("/auth/verify", response_model=Identity)
def verify(principal: ProjectAuth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return Identity(project_id=principal.project_id, key_id=principal.key_id)
