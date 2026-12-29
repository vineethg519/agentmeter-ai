"""Initial telemetry schema. Historical DDL is independent of ORM models."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_telemetry"
down_revision = None
branch_labels = None
depends_on = None


def s(name, length, nullable=False):
    return sa.Column(name, sa.String(length), nullable=nullable)


def stamp(name, nullable=False, default=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=sa.func.now() if default else None)


def money(name, nullable=False):
    return sa.Column(name, sa.Numeric(24, 12), nullable=nullable)


def upgrade():
    op.create_table("projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        s("name", 200), stamp("created_at", default=True))
    op.create_table("api_keys",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        stamp("created_at", default=True), stamp("revoked_at", nullable=True))
    op.create_index("ix_api_keys_project", "api_keys", ["project_id"])
    op.create_table("traces",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("trace_id", sa.String(128), primary_key=True),
        s("workflow", 200, True), s("task_id", 128, True),
        stamp("started_at", True), stamp("ended_at", True), s("status", 32, True),
        sa.CheckConstraint("ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at",
                           name=op.f("ck_traces_time_order")))
    op.create_index("ix_traces_project_started", "traces", ["project_id", "started_at"])
    op.create_index("ix_traces_project_task", "traces", ["project_id", "task_id"])
    op.create_table("spans",
        sa.Column("project_id", sa.Uuid(), primary_key=True),
        sa.Column("trace_id", sa.String(128), primary_key=True),
        sa.Column("span_id", sa.String(128), primary_key=True),
        s("parent_span_id", 128, True), s("name", 200, True), s("status", 32, True),
        sa.Column("duration_ms", sa.BigInteger()),
        sa.ForeignKeyConstraint(
            ["project_id", "trace_id"], ["traces.project_id", "traces.trace_id"]),
        sa.CheckConstraint("duration_ms >= 0", name=op.f("ck_spans_duration_nonnegative")),
        sa.CheckConstraint("parent_span_id <> span_id", name=op.f("ck_spans_not_self_parent")))
    op.create_table("events",
        sa.Column("project_id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.String(128), primary_key=True),
        s("trace_id", 128), s("span_id", 128), s("event_type", 64), s("schema_version", 16),
        stamp("occurred_at"), stamp("received_at", default=True), s("payload_hash", 64),
        sa.Column("payload", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "trace_id", "span_id"],
            ["spans.project_id", "spans.trace_id", "spans.span_id"]))
    op.create_index("ix_events_project_occurred", "events", ["project_id", "occurred_at"])
    op.create_index("ix_events_project_span", "events", ["project_id", "trace_id", "span_id"])
    op.create_table("price_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        s("provider", 64), s("model", 200), stamp("effective_at"),
        money("input_usd_per_million"), money("output_usd_per_million"),
        money("cached_input_usd_per_million", True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.UniqueConstraint("provider", "model", "effective_at", name="uq_price_version_identity"),
        sa.CheckConstraint(
            "input_usd_per_million >= 0 AND output_usd_per_million >= 0 "
            "AND cached_input_usd_per_million >= 0",
            name=op.f("ck_price_versions_nonnegative")))
    op.create_table("usage",
        sa.Column("project_id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.String(128), primary_key=True),
        s("provider", 64), s("model", 200),
        sa.Column("input_tokens", sa.BigInteger()),
        sa.Column("output_tokens", sa.BigInteger()),
        sa.Column("cached_input_tokens", sa.BigInteger()),
        sa.Column("price_version_id", sa.Uuid(), sa.ForeignKey("price_versions.id")),
        money("estimated_cost_usd", True),
        sa.ForeignKeyConstraint(["project_id", "event_id"], ["events.project_id", "events.event_id"]),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND cached_input_tokens >= 0",
            name=op.f("ck_usage_tokens_nonnegative")),
        sa.CheckConstraint("estimated_cost_usd >= 0", name=op.f("ck_usage_cost_nonnegative")),
        sa.CheckConstraint("estimated_cost_usd IS NULL OR price_version_id IS NOT NULL",
                           name=op.f("ck_usage_cost_requires_price")))
    op.create_index("ix_usage_price_version", "usage", ["price_version_id"])


def downgrade():
    for table in ("usage", "price_versions", "events", "spans", "traces", "api_keys", "projects"):
        op.drop_table(table)
