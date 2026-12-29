"""Admin-only, explicitly project-scoped telemetry reads."""

import base64
import binascii
import json
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Response
from sqlalchemy import and_, func, or_, select

from app.credentials import Admin, DB
from app.models import Event, Project, Span, Trace, Usage

router = APIRouter(prefix="/api/v1", tags=["analytics"])


def project_exists(session, project_id):
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")


def wire(value):
    return str(value) if value is not None else None


def metrics(row):
    return {
        "llm_calls": row.calls,
        "priced_calls": row.priced,
        "unknown_cost_calls": row.calls - row.priced,
        "known_cost_usd": wire(row.cost),
        "known_input_tokens": wire(row.inputs),
        "known_output_tokens": wire(row.outputs),
        "known_cached_tokens": wire(row.cached),
        "input_count_coverage": row.input_count,
        "output_count_coverage": row.output_count,
        "cached_count_coverage": row.cached_count,
    }


def usage_query(project_id):
    return select(
        func.count(Event.event_id).label("calls"),
        func.count(Usage.estimated_cost_usd).label("priced"),
        func.sum(Usage.estimated_cost_usd).label("cost"),
        func.sum(Usage.input_tokens).label("inputs"),
        func.sum(Usage.output_tokens).label("outputs"),
        func.sum(Usage.cached_input_tokens).label("cached"),
        func.count(Usage.input_tokens).label("input_count"),
        func.count(Usage.output_tokens).label("output_count"),
        func.count(Usage.cached_input_tokens).label("cached_count"),
    ).select_from(Event).outerjoin(Usage, and_(
        Usage.project_id == Event.project_id, Usage.event_id == Event.event_id,
    )).where(Event.project_id == project_id, Event.event_type == "llm.completed")


def window(start, end):
    end = end or datetime.now(timezone.utc)
    try:
        start = start or end - timedelta(days=7)
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        if not timedelta(0) < end - start <= timedelta(days=90):
            raise ValueError
    except (ValueError, OverflowError):
        raise HTTPException(422, "Use a timezone-aware window of up to 90 days") from None
    return start, end


@router.get("/analytics/overview")
def overview(
    project_id: UUID, admin: Admin, session: DB, response: Response,
    start: datetime | None = None, end: datetime | None = None,
):
    project_exists(session, project_id)
    start, end = window(start, end)
    response.headers["Cache-Control"] = "no-store"
    query = usage_query(project_id).where(Event.occurred_at >= start, Event.occurred_at < end)
    totals = metrics(session.execute(query).one())
    day = func.date_trunc("day", Event.occurred_at, "UTC").label("day")
    daily = session.execute(query.add_columns(day).group_by(day).order_by(day))
    models = session.execute(query.add_columns(Usage.provider, Usage.model).group_by(
        Usage.provider, Usage.model,
    ).order_by(func.count(Event.event_id).desc(), Usage.provider, Usage.model).limit(100))
    trace_count = session.scalar(select(func.count()).select_from(Trace).where(
        Trace.project_id == project_id, Trace.started_at >= start, Trace.started_at < end,
    ))
    return {
        "start": start, "end": end, "trace_count": trace_count, **totals,
        "daily": [{"day": row.day, **metrics(row)} for row in daily],
        "models": [{"provider": row.provider, "model": row.model, **metrics(row)}
                   for row in models],
    }


def encode_cursor(row):
    value = [row.started_at.isoformat() if row.started_at else None, row.trace_id]
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode()


def decode_cursor(value):
    try:
        decoded = json.loads(base64.b64decode(value, altchars=b"-_", validate=True))
        if not isinstance(decoded, list) or len(decoded) != 2:
            raise ValueError
        stamp, trace_id = decoded
        if not isinstance(trace_id, str) or not 1 <= len(trace_id) <= 128:
            raise ValueError
        if stamp is not None:
            stamp = datetime.fromisoformat(stamp)
            if stamp.utcoffset() is None:
                raise ValueError
            stamp = stamp.astimezone(timezone.utc)
        return stamp, trace_id
    except (ValueError, TypeError, UnicodeError, binascii.Error, OverflowError):
        raise HTTPException(422, "Invalid trace cursor") from None


def trace_info(row):
    return {key: getattr(row, key) for key in (
        "trace_id", "workflow", "task_id", "started_at", "ended_at", "status",
    )}


@router.get("/traces")
def traces(
    project_id: UUID, admin: Admin, session: DB, response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    project_exists(session, project_id)
    response.headers["Cache-Control"] = "no-store"
    query = select(Trace).where(Trace.project_id == project_id)
    if cursor:
        stamp, trace_id = decode_cursor(cursor)
        if stamp is None:
            query = query.where(Trace.started_at.is_(None), Trace.trace_id < trace_id)
        else:
            query = query.where(or_(
                Trace.started_at < stamp, Trace.started_at.is_(None),
                and_(Trace.started_at == stamp, Trace.trace_id < trace_id),
            ))
    rows = list(session.scalars(query.order_by(
        Trace.started_at.desc().nulls_last(), Trace.trace_id.desc(),
    ).limit(limit + 1)))
    return {
        "items": [trace_info(row) for row in rows[:limit]],
        "next_cursor": encode_cursor(rows[limit - 1]) if len(rows) > limit else None,
    }


@router.get("/traces/{trace_id}")
def trace_detail(
    trace_id: Annotated[str, Path(min_length=1, max_length=128)],
    project_id: UUID, admin: Admin, session: DB, response: Response,
):
    row = session.get(Trace, (project_id, trace_id))
    if row is None:
        raise HTTPException(404, "Trace not found")
    response.headers["Cache-Control"] = "no-store"
    spans = list(session.scalars(select(Span).where(
        Span.project_id == project_id, Span.trace_id == trace_id,
    ).order_by(Span.span_id).limit(501)))
    totals = metrics(session.execute(usage_query(project_id).where(
        Event.trace_id == trace_id,
    )).one())
    return {
        **trace_info(row), **totals, "spans_truncated": len(spans) > 500,
        "spans": [{
            "span_id": span.span_id, "parent_span_id": span.parent_span_id,
            "name": span.name, "status": span.status, "duration_ms": wire(span.duration_ms),
        } for span in spans[:500]],
    }
