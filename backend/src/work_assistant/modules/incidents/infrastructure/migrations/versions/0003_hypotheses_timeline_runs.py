"""hypotheses, timeline entries, investigator runs; the root cause's hypothesis (S6.3)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22 13:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "incidents"


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column("root_cause_hypothesis_id", sa.UUID(), nullable=True),
        schema=S,
    )
    op.create_table(
        "hypotheses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("investigation_id", sa.UUID(), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column(
            "evidence", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("next_check", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("added_by", sa.String(length=8), nullable=False),
        sa.Column("run", sa.Integer(), nullable=True),
        sa.Column("updated_by_run", sa.Integer(), nullable=True),
        sa.Column("edited", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hypotheses")),
        schema=S,
    )
    op.create_index(
        op.f("ix_incidents_hypotheses_investigation_id"),
        "hypotheses",
        ["investigation_id"],
        unique=False,
        schema=S,
    )
    op.create_table(
        "timeline_entries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("investigation_id", sa.UUID(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("what", sa.String(length=500), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("signal_id", sa.String(length=80), nullable=True),
        sa.Column("source", sa.String(length=300), nullable=True),
        sa.Column("run", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_timeline_entries")),
        schema=S,
    )
    op.create_index(
        op.f("ix_incidents_timeline_entries_investigation_id"),
        "timeline_entries",
        ["investigation_id"],
        unique=False,
        schema=S,
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("investigation_id", sa.UUID(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("agent_run_id", sa.String(length=80), nullable=False),
        sa.Column("repo", sa.Text(), nullable=True),
        sa.Column("commit", sa.String(length=64), nullable=True),
        sa.Column("repo_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column(
            "counts", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
        sa.UniqueConstraint("agent_run_id", name=op.f("uq_runs_agent_run_id")),
        schema=S,
    )
    op.create_index(
        op.f("ix_incidents_runs_investigation_id"),
        "runs",
        ["investigation_id"],
        unique=False,
        schema=S,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_incidents_runs_investigation_id"), table_name="runs", schema=S)
    op.drop_table("runs", schema=S)
    op.drop_index(
        op.f("ix_incidents_timeline_entries_investigation_id"),
        table_name="timeline_entries",
        schema=S,
    )
    op.drop_table("timeline_entries", schema=S)
    op.drop_index(
        op.f("ix_incidents_hypotheses_investigation_id"), table_name="hypotheses", schema=S
    )
    op.drop_table("hypotheses", schema=S)
    op.drop_column("investigations", "root_cause_hypothesis_id", schema=S)
