from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Table,
    Text,
    Time,
)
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
    # S4.2: reflections (saved as I type), energy, tomorrow's top 3, todo choices, closing.
    Column("went_well", Text, nullable=False, server_default=""),
    Column("blockers", Text, nullable=False, server_default=""),
    Column("energy", SmallInteger, nullable=True),
    Column("top3", JSONB, nullable=False, server_default="[]"),  # [{"title", "todo_id"}]
    Column("choices", JSONB, nullable=False, server_default="{}"),  # {todo_id: {"kind", "date"}}
    Column("closed_at", DateTime(timezone=True), nullable=True),
    Column("closing", JSONB, nullable=True),  # the summary when the day closed (M4-D10)
    Column("reopened_at", DateTime(timezone=True), nullable=True),
    # S4.3: the day coach's facts, suggestions and runs.
    Column("facts", JSONB, nullable=False, server_default="[]"),
    Column("suggestions", JSONB, nullable=False, server_default="[]"),
    Column("coach", JSONB, nullable=False, server_default="{}"),
    Column("started_at", DateTime(timezone=True), nullable=True),  # S4.4
    Column("version", Integer, nullable=False),
)


# The reminder to close the day (S4.5): one row; no row = not asked yet (M4-D16).
reminder = Table(
    "reminder",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("enabled", Boolean, nullable=False),
    Column("at", Time, nullable=False),
    Column("weekdays", String(20), nullable=False),  # "0,1,2,3,4" (0 = Monday)
    Column("answered_at", DateTime(timezone=True), nullable=True),
    Column("last_shown_on", Date, nullable=True),
    Column("version", Integer, nullable=False),
)
