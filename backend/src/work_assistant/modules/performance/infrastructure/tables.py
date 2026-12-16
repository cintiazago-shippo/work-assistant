from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, Table
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("performance")

goals = Table(
    "goals",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("title", String(200), nullable=False),
    Column("period_kind", String(10), nullable=False),
    Column("period_start", Date, nullable=False),
    Column("period_end", Date, nullable=False),
    Column("kind", String(20), nullable=False),
    Column("target", Integer, nullable=False),
    Column("progress", Integer, nullable=False),
    # Roll-up (PRF-FR-03): same table, same schema.
    Column("parent_id", UUID(as_uuid=True), ForeignKey("performance.goals.id"), nullable=True),
    Column("status", String(10), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    Index("ix_goals_period", "period_kind", "period_start"),
)

# The daily review (S4.1): one row per work day (M4-D6).
daily_reviews = Table(
    "daily_reviews",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("date", Date, nullable=False, unique=True),
    Column("status", String(10), nullable=False),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    # [{"todo_id", "title", "priority"}, ...]: the Today list when the day was planned (M4-D7).
    Column("planned", JSONB, nullable=False),
    Column("planned_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)
