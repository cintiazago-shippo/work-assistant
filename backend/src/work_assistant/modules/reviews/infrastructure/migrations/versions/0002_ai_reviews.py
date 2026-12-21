"""create ai_reviews (S5.3)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_reviews",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("head_sha", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("checkout", sa.Boolean(), nullable=False),
        sa.Column("checkout_note", sa.String(length=300), nullable=True),
        sa.Column("diff", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("risk", sa.String(length=10), nullable=True),
        sa.Column("risk_reason", sa.Text(), nullable=True),
        sa.Column("findings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_reviews")),
        sa.UniqueConstraint("run_id", name=op.f("uq_ai_reviews_run_id")),
        schema="reviews",
    )
    op.create_index(
        op.f("ix_reviews_ai_reviews_request_id"),
        "ai_reviews",
        ["request_id", "started_at"],
        unique=False,
        schema="reviews",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_reviews_ai_reviews_request_id"), table_name="ai_reviews", schema="reviews"
    )
    op.drop_table("ai_reviews", schema="reviews")
