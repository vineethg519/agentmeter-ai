"""Transactional PostgreSQL ingestion. Serialize writers per project."""
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.event_schemas import EventResult, TelemetryEvent
from app.models import Event, Project, Span, Trace, Usage
from app.pricing import estimate_cost, resolve_price


def canonical(event: TelemetryEvent) -> tuple[dict, str]:
    payload = event.model_dump(mode="json")
    # Preserve historical 1.0 event digests when new optional fields are absent/null.
    if payload.get("usage") is not None:
        for field in ("cache_write_5m_tokens", "cache_write_1h_tokens"):
            if payload["usage"].get(field) is None:
                payload["usage"].pop(field, None)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return payload, hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def ingest(session: Session, project_id: UUID, events: list[TelemetryEvent]) -> list[EventResult]:
    # A project row lock serializes all writers in this MVP, including across workers.
    # Every ingestion path must acquire it before inspecting or writing projections.
    if session.scalar(select(Project.id).where(Project.id == project_id).with_for_update()) is None:
        raise HTTPException(401, "Invalid credentials")
    results = []
    touched_traces = set()
    touched_spans = set()
    for item in events:
        payload, digest = canonical(item)
        existing = session.get(Event, (project_id, item.event_id))
        if existing is not None:
            if existing.payload_hash != digest:
                raise HTTPException(409, "Event ID conflicts with stored payload")
            results.append(EventResult(event_id=item.event_id, status="duplicate"))
            continue
        session.execute(insert(Trace).values(
            project_id=project_id, trace_id=item.trace_id
        ).on_conflict_do_nothing(index_elements=["project_id", "trace_id"]))
        session.execute(insert(Span).values(
            project_id=project_id, trace_id=item.trace_id, span_id=item.span_id
        ).on_conflict_do_nothing(index_elements=["project_id", "trace_id", "span_id"]))
        session.add(Event(
            project_id=project_id, event_id=item.event_id, trace_id=item.trace_id,
            span_id=item.span_id, event_type=item.event_type, schema_version=item.schema_version,
            occurred_at=item.occurred_at, payload_hash=digest, payload=payload,
        ))
        session.flush()
        if item.event_type == "llm.completed":
            counts = item.usage.model_dump() if item.usage else {}
            price = resolve_price(session, item.provider, item.model, item.occurred_at)
            cost = estimate_cost(price, counts.get("input_tokens"),
                                 counts.get("output_tokens"), counts.get("cached_input_tokens"),
                                 provider=item.provider,
                                 cache_write_5m_tokens=counts.get("cache_write_5m_tokens"),
                                 cache_write_1h_tokens=counts.get("cache_write_1h_tokens"))
            session.add(Usage(
                project_id=project_id, event_id=item.event_id,
                provider=item.provider, model=item.model,
                price_version_id=price.id if price else None,
                estimated_cost_usd=cost, **counts,
            ))
        touched_traces.add(item.trace_id)
        touched_spans.add((item.trace_id, item.span_id))
        results.append(EventResult(event_id=item.event_id, status="accepted"))
    for trace_id in sorted(touched_traces):
        project_trace(session, project_id, trace_id)
    for trace_id, span_id in sorted(touched_spans):
        project_span(session, project_id, trace_id, span_id)
    session.commit()
    return results


def project_trace(session: Session, project_id: UUID, trace_id: str) -> None:
    # Derive deterministically from immutable events, not arrival order.
    rows = list(session.scalars(select(Event).where(
        Event.project_id == project_id, Event.trace_id == trace_id
    ).order_by(Event.occurred_at, Event.event_id)))
    trace = session.get(Trace, (project_id, trace_id))
    trace.started_at = rows[0].occurred_at
    trace.ended_at = rows[-1].occurred_at if any(
        e.event_type == "trace.completed" for e in rows) else None
    trace.workflow = next((e.payload["workflow"] for e in rows
                           if e.payload.get("workflow") is not None), None)
    trace.task_id = next((e.payload["task_id"] for e in rows
                          if e.payload.get("task_id") is not None), None)
    trace.status = next((e.payload["status"] for e in reversed(rows)
                         if e.event_type == "trace.completed" and e.payload.get("status")), None)


def project_span(session: Session, project_id: UUID, trace_id: str, span_id: str) -> None:
    rows = list(session.scalars(select(Event).where(
        Event.project_id == project_id, Event.trace_id == trace_id, Event.span_id == span_id
    ).order_by(Event.occurred_at, Event.event_id)))
    span = session.get(Span, (project_id, trace_id, span_id))
    for field in ("parent_span_id", "name"):
        setattr(span, field, next((e.payload[field] for e in rows
                                  if e.payload.get(field) is not None), None))
    for field in ("status", "duration_ms"):
        setattr(span, field, next((e.payload[field] for e in reversed(rows)
                                  if e.payload.get(field) is not None), None))
