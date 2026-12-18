from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("reviews")

#: One row per PR that has waited on my review (inactive once the request is gone).
review_requests = Table(
    "review_requests",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("owner", String(100), nullable=False),
    Column("repo", String(100), nullable=False),
    Column("number", Integer, nullable=False),
    Column("url", String(500), nullable=False),
    Column("title", String(500), nullable=False),
    Column("author", String(100), nullable=False),
    Column("author_is_bot", Boolean, nullable=False),
    Column("draft", Boolean, nullable=False),
    Column("labels", JSONB, nullable=False),
    Column("additions", Integer, nullable=False),
    Column("deletions", Integer, nullable=False),
    Column("changed_files", Integer, nullable=False),
    Column("head_sha", String(64), nullable=False),
    Column("head_branch", String(300), nullable=False),
    Column("ci", String(20), nullable=False),
    Column("stacked", Integer, nullable=False),
    Column("to_me", Boolean, nullable=False),
    Column("teams", JSONB, nullable=False),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("active", Boolean, nullable=False),
    Column("status", String(30), nullable=False),
    Column("snooze_until", DateTime(timezone=True), nullable=True),
    Column("snooze_head_sha", String(64), nullable=True),
    Column("order_key", Float, nullable=True),
    Column("synced_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    UniqueConstraint("owner", "repo", "number"),
)
