from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    text,
)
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
    # [{"path", "name", "base_branch"}, ...] (TSK-FR-02)
    Column("repos", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("active_run_ids", JSONB, nullable=False),
    # {"version", "summary", "spec_md", "acceptance_criteria", "risks", "steps": [{"n",
    #  "title", "description_md", "acceptance_criteria", "repo_path", "files"}], "source",
    #  "created_at", "approved_at"} (TSK-FR-03)
    Column("plan", JSONB, nullable=True),
    Column("planner_run_id", String(64), nullable=True),
    Column("planning_error", Text, nullable=True),
    # [{"id", "kind", "title", "url", "file": {"name", "size", "media_type", "type"},
    #   "added_at", "last_read": {"at", "chars"}}] (TSK-FR-15)
    Column("context", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    #: The plan's steps that have started (S3.5): [{n, branch, start_point, status, run_ids,
    #: started_at, finished_at, cost_usd, summary, reason}]
    Column("steps", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    #: *Start all* (M3-D24): step numbers still to start, and the context documents chosen.
    Column("step_queue", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("queue_context_ids", JSONB, nullable=True),
    #: PR sync (S3.7): last run, why it couldn't reach GitHub; *Not yet* on the done hint;
    #: when its worktrees and merged branches were removed.
    Column("prs_synced_at", DateTime(timezone=True), nullable=True),
    Column("prs_sync_error", Text, nullable=True),
    Column("done_hint_dismissed", Boolean, nullable=False, server_default=text("false")),
    Column("cleaned_up_at", DateTime(timezone=True), nullable=True),
    #: When it last moved to Done (S3.5.2).
    Column("done_at", DateTime(timezone=True), nullable=True),
    Column("origin", JSONB, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    Index("ix_tasks_status_updated", "status", "updated_at"),
    Index("ix_tasks_jira_key", "jira_key"),
)

# Repos picked for tasks of each Jira project, to suggest them first next time (M3-D9).
project_repos = Table(
    "project_repos",
    metadata,
    Column("project", String(50), nullable=False),
    Column("path", String(1000), nullable=False),
    Column("uses", Integer, nullable=False),
    Column("last_used_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("project", "path"),
)
