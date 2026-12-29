"""Relational schema for the telemetry MVP."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

MONEY = Numeric(24, 12)
TOKEN = BigInteger


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class APIKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_api_keys_project", "project_id"),)


class Trace(Base):
    __tablename__ = "traces"
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    workflow: Mapped[str | None] = mapped_column(String(200))
    task_id: Mapped[str | None] = mapped_column(String(128))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str | None] = mapped_column(String(32))
    __table_args__ = (
        Index("ix_traces_project_started", "project_id", "started_at"),
        Index("ix_traces_project_task", "project_id", "task_id"),
        CheckConstraint(
            "ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at",
            name="time_order",
        ),
    )


class Span(Base):
    __tablename__ = "spans"
    project_id: Mapped[UUID] = mapped_column(primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    span_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    parent_span_id: Mapped[str | None] = mapped_column(String(128))
    name: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str | None] = mapped_column(String(32))
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "trace_id"], ["traces.project_id", "traces.trace_id"]
        ),
        CheckConstraint("duration_ms >= 0", name="duration_nonnegative"),
        CheckConstraint("parent_span_id <> span_id", name="not_self_parent"),
    )


class Event(Base):
    __tablename__ = "events"
    project_id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(128))
    span_id: Mapped[str] = mapped_column(String(128))
    event_type: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[str] = mapped_column(String(16))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payload_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "trace_id", "span_id"],
            ["spans.project_id", "spans.trace_id", "spans.span_id"],
        ),
        Index("ix_events_project_occurred", "project_id", "occurred_at"),
        Index("ix_events_project_span", "project_id", "trace_id", "span_id"),
    )


class PriceVersion(Base):
    __tablename__ = "price_versions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(200))
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    input_usd_per_million: Mapped[Decimal] = mapped_column(MONEY)
    output_usd_per_million: Mapped[Decimal] = mapped_column(MONEY)
    cached_input_usd_per_million: Mapped[Decimal | None] = mapped_column(MONEY)
    cache_write_5m_usd_per_million: Mapped[Decimal | None] = mapped_column(MONEY)
    cache_write_1h_usd_per_million: Mapped[Decimal | None] = mapped_column(MONEY)
    source: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("provider", "model", "effective_at", name="uq_price_version_identity"),
        CheckConstraint("cache_write_5m_usd_per_million >= 0 AND "
                        "cache_write_1h_usd_per_million >= 0", name="cache_write_nonnegative"),
        CheckConstraint(
            "input_usd_per_million >= 0 AND output_usd_per_million >= 0 "
            "AND cached_input_usd_per_million >= 0",
            name="nonnegative",
        ),
    )


class Usage(Base):
    __tablename__ = "usage"
    project_id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(200))
    input_tokens: Mapped[int | None] = mapped_column(TOKEN)
    output_tokens: Mapped[int | None] = mapped_column(TOKEN)
    cached_input_tokens: Mapped[int | None] = mapped_column(TOKEN)
    cache_write_5m_tokens: Mapped[int | None] = mapped_column(TOKEN)
    cache_write_1h_tokens: Mapped[int | None] = mapped_column(TOKEN)
    price_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("price_versions.id"))
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(MONEY)
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "event_id"], ["events.project_id", "events.event_id"]),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND cached_input_tokens >= 0",
            name="tokens_nonnegative",
        ),
        CheckConstraint("cache_write_5m_tokens >= 0 AND cache_write_1h_tokens >= 0",
                        name="cache_write_nonnegative"),
        CheckConstraint("estimated_cost_usd >= 0", name="cost_nonnegative"),
        CheckConstraint(
            "estimated_cost_usd IS NULL OR price_version_id IS NOT NULL",
            name="cost_requires_price",
        ),
        Index("ix_usage_price_version", "price_version_id"),
    )
