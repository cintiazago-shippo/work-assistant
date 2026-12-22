from sqlalchemy import Boolean, Column, DateTime, Index, Integer, String, Table, Text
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
    Column("version", Integer, nullable=False),
    Index("ix_incidents_investigations_updated_at", "updated_at"),
)
