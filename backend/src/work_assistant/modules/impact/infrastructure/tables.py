from sqlalchemy import (
    Boolean,
    Column,
    Date,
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

metadata = schema_metadata("impact")

# What I delivered (F8). S3.5.1: my merged GitHub PRs, measured once when imported.
deliveries = Table(
    "deliveries",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("source", String(20), nullable=False),
    Column("external_id", String(300), nullable=False),
    Column("url", Text, nullable=False),
    Column("title", String(300), nullable=False),
    Column("repo", String(200), nullable=False),
    Column("author", String(100), nullable=False),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    Column("merged_at", DateTime(timezone=True), nullable=False),
    Column("first_commit_at", DateTime(timezone=True), nullable=True),
    Column("base", String(255), nullable=False),
    Column("stacked", Boolean, nullable=False),
    Column("additions", Integer, nullable=False),
    Column("deletions", Integer, nullable=False),
    Column("files", Integer, nullable=False),
    Column("test_files", Integer, nullable=False),
    Column("cycle_time_s", Integer, nullable=True),
    Column("review_rounds", Integer, nullable=False),
    Column("review_comments", Integer, nullable=False),
    Column("reviewers", JSONB, nullable=False),
    Column("imported_at", DateTime(timezone=True), nullable=False),
    # S3.5.2 — PRs: the branch and the tickets it names (NULL: not read yet)
    Column("head_ref", String(255), nullable=True),
    Column("jira_keys", JSONB(none_as_null=True), nullable=True),  # None → SQL NULL
    # S3.5.2 — tickets (``merged_at`` holds the resolution time)
    Column("issue_type", String(50), nullable=True),
    Column("priority", String(50), nullable=True),
    Column("points", Float, nullable=True),
    Column("project", String(50), nullable=True),
    Column("epic_key", String(50), nullable=True),
    Column("epic_title", String(300), nullable=True),
    Column("role", String(10), nullable=True),
    # S3.5.3 — the complexity rating: the AI's part, mine, and the latest run
    Column("ai_level", String(20), nullable=True),
    Column("rating_reason", String(200), nullable=True),
    Column("rating_model", String(50), nullable=True),
    Column("rated_at", DateTime(timezone=True), nullable=True),
    Column("my_level", String(20), nullable=True),
    Column("my_level_at", DateTime(timezone=True), nullable=True),
    Column("rating_run_id", String(64), nullable=True),
    Column("rating_run_auto", Boolean, nullable=False, server_default="false"),
    Column("rating_run_at", DateTime(timezone=True), nullable=True),
    Column("rating_cost_usd", Float, nullable=False, server_default="0"),
    Column("rating_error", String(300), nullable=True),
    # S3.5.4 — my curation
    Column("pinned", Boolean, nullable=False, server_default="false"),
    Column("hidden", Boolean, nullable=False, server_default="false"),
    Column("note", String(300), nullable=True),
    Column("version", Integer, nullable=False),
    UniqueConstraint("source", "external_id", name="uq_deliveries_source_external_id"),
    Index("ix_deliveries_merged_at", "merged_at"),
    Index("ix_deliveries_rating_run_id", "rating_run_id"),
)

# PRs by others that I reviewed (M3.5-D11).
reviews = Table(
    "reviews",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("external_id", String(300), nullable=False, unique=True),
    Column("url", Text, nullable=False),
    Column("title", String(300), nullable=False),
    Column("repo", String(200), nullable=False),
    Column("author", String(100), nullable=False),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    Column("states", String(100), nullable=False),  # "APPROVED,COMMENTED"
    Column("my_comments", Integer, nullable=False),
    Column("first_review_at", DateTime(timezone=True), nullable=False),
    Column("pr_state", String(10), nullable=False),
    Column("pr_merged_at", DateTime(timezone=True), nullable=True),
    Column("version", Integer, nullable=False),
    Index("ix_reviews_first_review_at", "first_review_at"),
)

# The import's state: one row.
import_runs = Table(
    "import_runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("cursor", DateTime(timezone=True), nullable=True),
    Column("last_success_at", DateTime(timezone=True), nullable=True),
    Column("last_error", String(300), nullable=True),
    Column("retry_at", DateTime(timezone=True), nullable=True),
    Column("prs", Integer, nullable=False),
    Column("reviews", Integer, nullable=False),
    Column("tickets", Integer, nullable=False, server_default="0"),
    Column("jira_cursor", DateTime(timezone=True), nullable=True),
    Column("jira_error", String(300), nullable=True),
    Column("version", Integer, nullable=False),
)


# S3.5.5 — my name on the slides (one row) and each period's "What's next"
settings = Table(
    "settings",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("presenter_name", String(80), nullable=True),
)

whats_next = Table(
    "whats_next",
    metadata,
    Column("first_day", Date, primary_key=True),
    Column("last_day", Date, primary_key=True),
    Column("text", String(1000), nullable=False),
)
