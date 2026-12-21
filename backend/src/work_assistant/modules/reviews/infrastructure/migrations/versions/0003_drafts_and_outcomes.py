"""draft comments and finding outcomes (S5.4)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_reviews",
        sa.Column(
            "outcomes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        schema="reviews",
    )
    op.create_table(
        "draft_comments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("file", sa.String(length=1000), nullable=False),
        sa.Column("line", sa.Integer(), nullable=True),
        sa.Column("side", sa.String(length=3), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("finding_id", sa.String(length=20), nullable=True),
        sa.Column("head_sha", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_draft_comments")),
        schema="reviews",
    )
    op.create_index(
        op.f("ix_reviews_draft_comments_request_id"),
        "draft_comments",
        ["request_id"],
        unique=False,
        schema="reviews",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_reviews_draft_comments_request_id"), table_name="draft_comments", schema="reviews"
    )
    op.drop_table("draft_comments", schema="reviews")
    op.drop_column("ai_reviews", "outcomes", schema="reviews")
