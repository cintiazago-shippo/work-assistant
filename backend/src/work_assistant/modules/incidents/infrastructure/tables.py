from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String, Table, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("incidents")

investigations = Table(
    "investigations",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("number", Integer, nullable=False, unique=True),
    Column("kind", String(16), nullable=False),
    Column("title", String(200), nullable=False),
    Column("severity", String(8), nullable=False),
    Column("status", String(16), nullable=False),
    Column("sources", JSONB, nullable=False, server_default="[]"),
    Column("notes_md", Text, nullable=False, server_default=""),
    Column("root_cause_md", Text, nullable=True),
    Column("root_cause_unknown", Boolean, nullable=False, server_default="false"),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("resolved_at", DateTime(timezone=True), nullable=True),
    Column("closed_at", DateTime(timezone=True), nullable=True),
    Column("root_cause_hypothesis_id", UUID(as_uuid=True), nullable=True),
    Column("fix_task_id", String(80), nullable=True, index=True),
    Column("fix_task_title", String(200), nullable=True),
    Column("fix_task_done", Boolean, nullable=False, server_default="false"),
    Column("version", Integer, nullable=False),
    Index("ix_incidents_investigations_updated_at", "updated_at"),
)

signals = Table(
    "signals",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("investigation_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("source", String(300), nullable=True),
    Column("kind", String(30), nullable=False),
    Column("title", String(200), nullable=False),
    Column("body_md", Text, nullable=False, server_default=""),
    Column("data", JSONB, nullable=False, server_default="{}"),
    Column("url", Text, nullable=True),
    Column("at", DateTime(timezone=True), nullable=True),
    Column("added_by", String(8), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)

hypotheses = Table(
    "hypotheses",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("investigation_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("statement", Text, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("evidence", JSONB, nullable=False, server_default="[]"),
    Column("next_check", Text, nullable=False, server_default=""),
    Column("status", String(16), nullable=False),
    Column("added_by", String(8), nullable=False),
    Column("run", Integer, nullable=True),
    Column("updated_by_run", Integer, nullable=True),
    Column("edited", Boolean, nullable=False, server_default="false"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)

timeline_entries = Table(
    "timeline_entries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("investigation_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("what", String(500), nullable=False),
    Column("kind", String(8), nullable=False),
    Column("url", Text, nullable=True),
    Column("signal_id", String(80), nullable=True),
    Column("source", String(300), nullable=True),
    Column("run", Integer, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)

runs = Table(
    "runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("investigation_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("number", Integer, nullable=False),
    Column("agent_run_id", String(80), nullable=False, unique=True),
    Column("repo", Text, nullable=True),
    Column("commit", String(64), nullable=True),
    Column("repo_note", Text, nullable=True),
    Column("status", String(16), nullable=False),
    Column("summary", Text, nullable=False, server_default=""),
    Column("reason", Text, nullable=True),
    Column("cost_usd", Float, nullable=True),
    Column("counts", JSONB, nullable=False, server_default="{}"),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("profile", String(16), nullable=False, server_default="investigator"),
    Column("hypothesis_id", UUID(as_uuid=True), nullable=True),
    Column("branch", Text, nullable=True),
    Column("repro", JSONB, nullable=True),
    Column("version", Integer, nullable=False),
)
