from sqlalchemy import Column, DateTime, Index, Integer, String, Table, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from work_assistant.shared_kernel.infrastructure.db import schema_metadata

metadata = schema_metadata("tasks")

tasks = Table(
    "tasks",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("title", String(200), nullable=False),
    Column("status", String(20), nullable=False),
    Column("description_md", Text, nullable=False),
    Column("notes_md", Text, nullable=False),
    Column("jira_key", String(50), nullable=True),
    # {"key", "url", "status", "issue_type", "priority", "project", "parent_key", "labels",
    #  "components"}: the ticket when the task was created (M3-D10)
    Column("jira", JSONB, nullable=True),
    # [{"id", "kind", "title", "url", "content_md", "source", "run_id", "created_at"}, ...]
    Column("outcomes", JSONB, nullable=False),
    Column("active_run_ids", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    Index("ix_tasks_status_updated", "status", "updated_at"),
    Index("ix_tasks_jira_key", "jira_key"),
)
