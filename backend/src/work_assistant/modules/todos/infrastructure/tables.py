from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("todos")

todos = Table(
    "todos",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("title", String(500), nullable=False),
    Column("notes", Text, nullable=True),
    Column("status", String(20), nullable=False),
    Column("priority", String(20), nullable=False),
    Column("due_date", Date, nullable=False),
    # Fractional index: compared character by character, hence the C collation.
    Column("order_key", String(200, collation="C"), nullable=False),
    Column("tags", JSONB, nullable=False),  # ["reviews", ...]
    Column("links", JSONB, nullable=False),  # [{"system", "key", "url"}, ...]
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    Column("deleted_at", DateTime(timezone=True), nullable=True),
    Column("source", String(20), nullable=True),  # None: typed in the app; "mcp" (M2-D18)
    # One of that day's top 3 (S4.4, M4-D12): the day and the rank (1-3).
    Column("pinned_on", Date, nullable=True),
    Column("pin_rank", SmallInteger, nullable=True),
    Column("version", Integer, nullable=False),
    Index(
        "ix_todos_open_by_due_date",
        "due_date",
        "order_key",
        postgresql_where=text("status = 'open' AND deleted_at IS NULL"),
    ),
    Index("ix_todos_completed_at", "completed_at"),
)
