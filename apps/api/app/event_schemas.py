"""Versioned, metadata-only telemetry contract."""
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator,
    model_validator,
)

Identifier = Annotated[str, StringConstraints(
    min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$", strict=True)]
Label = Annotated[str, StringConstraints(
    min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:/-]+$", strict=True)]
Provider = Annotated[str, StringConstraints(
    min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$", strict=True)]
Count = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]


class Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TokenUsage(Metadata):
    input_tokens: Count | None = None
    output_tokens: Count | None = None
    cached_input_tokens: Count | None = None
    cache_write_5m_tokens: Count | None = None
    cache_write_1h_tokens: Count | None = None


class TelemetryEvent(Metadata):
    schema_version: Literal["1.0"]
    event_id: Identifier
    trace_id: Identifier
    span_id: Identifier
    parent_span_id: Identifier | None = None
    event_type: Literal[
        "trace.started", "trace.completed", "span.started", "span.completed",
        "llm.completed", "tool.completed", "task.completed",
    ]
    occurred_at: AwareDatetime
    workflow: Label | None = None
    task_id: Identifier | None = None
    name: Label | None = None
    provider: Provider | None = None
    model: Label | None = None
    usage: TokenUsage | None = None
    duration_ms: Count | None = None
    status: Literal["success", "failure", "error", "cancelled"] | None = None

    @field_validator("occurred_at", mode="before")
    @classmethod
    def require_timestamp_string(cls, value):
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Timestamp must be ISO 8601 with timezone")
        return value

    @field_validator("occurred_at")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        try:
            return value.astimezone(timezone.utc)
        except OverflowError as error:
            raise ValueError("Timestamp outside UTC range") from error

    @model_validator(mode="after")
    def consistency(self):
        if self.parent_span_id == self.span_id:
            raise ValueError("A span cannot parent itself")
        if self.event_type == "llm.completed":
            if not self.provider or not self.model:
                raise ValueError("LLM events require provider and model")
        elif self.usage is not None or self.provider is not None or self.model is not None:
            raise ValueError("Only LLM events may carry model usage")
        if self.event_type == "task.completed" and (
            not self.task_id or self.status not in {"success", "failure"}
        ):
            raise ValueError("Task outcome requires task ID and success/failure")
        if self.event_type.endswith(".started") and self.status is not None:
            raise ValueError("Start events cannot have terminal status")
        return self


class EventBatch(Metadata):
    events: Annotated[list[TelemetryEvent], Field(min_length=1, max_length=100)]


class EventResult(Metadata):
    event_id: str
    status: Literal["accepted", "duplicate"]


class BatchResult(Metadata):
    results: list[EventResult]
