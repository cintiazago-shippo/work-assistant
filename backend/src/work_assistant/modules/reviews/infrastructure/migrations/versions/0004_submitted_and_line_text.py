"""submitted reviews and drafts' line text (S5.5)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "review_requests",
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        schema="reviews",
    )
    op.add_column(
        "draft_comments", sa.Column("line_text", sa.Text(), nullable=True), schema="reviews"
    )


def downgrade() -> None:
    op.drop_column("draft_comments", "line_text", schema="reviews")
    op.drop_column("review_requests", "submitted_at", schema="reviews")
