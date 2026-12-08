from sqlalchemy import Column, DateTime, Index, Integer, String, Table, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("activity")

entries = Table(
    "entries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    # One entry per source event: redelivered events are ignored.
    Column("source_event_id", UUID(as_uuid=True), nullable=False, unique=True),
    Column("source_event_type", String(200), nullable=False),
    Column("kind", String(100), nullable=False),
    Column("item_module", String(100), nullable=False),
    Column("item_type", String(100), nullable=False),
    Column("item_id", String(200), nullable=False),
    Column("summary", Text, nullable=False),
    Column("metadata", JSONB, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    Index("ix_entries_occurred_at_id", "occurred_at", "id"),
    Index("ix_entries_kind_occurred_at", "kind", "occurred_at"),
)
