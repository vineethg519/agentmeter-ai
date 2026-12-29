from fastapi import APIRouter, Response

from app.credentials import DB, ProjectAuth
from app.event_schemas import BatchResult, EventBatch, EventResult, TelemetryEvent
from app.ingestion import ingest

router = APIRouter(prefix="/api/v1/events", tags=["telemetry"])


@router.post("", response_model=EventResult, status_code=201)
def single(body: TelemetryEvent, principal: ProjectAuth, session: DB, response: Response):
    result = ingest(session, principal.project_id, [body])[0]
    if result.status == "duplicate":
        response.status_code = 200
    return result


@router.post("/batch", response_model=BatchResult)
def batch(body: EventBatch, principal: ProjectAuth, session: DB):
    return BatchResult(results=ingest(session, principal.project_id, body.events))
