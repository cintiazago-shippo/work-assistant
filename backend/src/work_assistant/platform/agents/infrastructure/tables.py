from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("agents")

runs = Table(
    "runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("profile", String(50), nullable=False),
    Column("title", String(200), nullable=False),
    Column("instructions", Text, nullable=False),
    Column("owner", JSONB, nullable=True),  # {"module", "type", "id"}
    Column("workspace", JSONB, nullable=False),
    Column("limits", JSONB, nullable=False),
    Column("status", String(20), nullable=False),
    Column("status_reason", Text, nullable=True),
    Column("approvals", JSONB, nullable=False),
    Column("cost_usd", Float, nullable=False),
    Column("turns", Integer, nullable=False),
    Column("session_id", String(200), nullable=True),
    Column("summary", Text, nullable=True),
    Column("parent_id", UUID(as_uuid=True), ForeignKey("agents.runs.id"), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=True),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    #: MCP servers chosen for the run (M2-D13), by name.
    Column("mcp_servers", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    #: Structured output of the run (profiles with an output schema, M3-D6).
    Column("output", JSONB, nullable=True),
    #: The context documents the run was given (S3.4b): [{file_name, title, kind, source,
    #: size, unit}]
    Column("context_docs", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    #: The finished run whose worktree this one took over, and the runtime session it
    #: continues (S3.5, M3-D25).
    Column("continues_id", UUID(as_uuid=True), ForeignKey("agents.runs.id"), nullable=True),
    Column("resume_session", String(200), nullable=True),
    Column("version", Integer, nullable=False),
    Index("ix_runs_status", "status"),
    Index("ix_runs_created_at", "created_at"),
    Index("ix_runs_started_at", "started_at"),
)

# The audit trail of every run (SEC-NFR-05): append-only.
run_events = Table(
    "run_events",
    metadata,
    Column(
        "run_id",
        UUID(as_uuid=True),
        ForeignKey("agents.runs.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("seq", Integer, nullable=False),
    Column("kind", String(30), nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("run_id", "seq", name="uq_run_events_run_id_seq"),
)
