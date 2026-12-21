from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Table,
    Text,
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
    Column("submitted_at", DateTime(timezone=True), nullable=True),
    Column("version", Integer, nullable=False),
    UniqueConstraint("owner", "repo", "number"),
)

#: One row per pr-reviewer run (S5.3); the latest per request is shown.
ai_reviews = Table(
    "ai_reviews",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("request_id", UUID(as_uuid=True), nullable=False),
    Column("run_id", String(64), nullable=False, unique=True),
    Column("head_sha", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("checkout", Boolean, nullable=False),
    Column("checkout_note", String(300), nullable=True),
    #: {file: {"new": [[first, last], ...], "old": [...]}}: lines an inline comment can go on
    Column("diff", JSONB, nullable=False),
    Column("model", String(40), nullable=False),
    Column("summary", Text, nullable=True),
    Column("risk", String(10), nullable=True),
    Column("risk_reason", Text, nullable=True),
    Column("findings", JSONB, nullable=False),
    Column("cost_usd", Float, nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("error", Text, nullable=True),
    #: {finding id: {"state": "accepted" | "dismissed", "draft_id": ...}} (S5.4)
    Column("outcomes", JSONB, nullable=False, server_default="{}"),
    Column("version", Integer, nullable=False),
    Index(None, "request_id", "started_at"),
)

#: Comments I'm writing on a PR (S5.4); posted only when I click Post review (S5.5).
draft_comments = Table(
    "draft_comments",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("request_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("file", String(1000), nullable=False),
    Column("line", Integer, nullable=True),
    Column("side", String(3), nullable=False),
    Column("body", Text, nullable=False),
    Column("finding_id", String(20), nullable=True),
    Column("head_sha", String(64), nullable=False),
    Column("line_text", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)
