from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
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
    Column("version", Integer, nullable=False),
    UniqueConstraint("source", "external_id", name="uq_deliveries_source_external_id"),
    Index("ix_deliveries_merged_at", "merged_at"),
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
    Column("version", Integer, nullable=False),
)
