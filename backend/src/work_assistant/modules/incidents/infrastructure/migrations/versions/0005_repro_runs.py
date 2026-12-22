"""reproducer runs (S6.5)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22 16:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "incidents"


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("profile", sa.String(length=16), server_default="investigator", nullable=False),
        schema=S,
    )
    op.add_column("runs", sa.Column("hypothesis_id", sa.UUID(), nullable=True), schema=S)
    op.add_column("runs", sa.Column("branch", sa.Text(), nullable=True), schema=S)
    op.add_column(
        "runs",
        sa.Column("repro", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema=S,
    )


def downgrade() -> None:
    op.drop_column("runs", "repro", schema=S)
    op.drop_column("runs", "branch", schema=S)
    op.drop_column("runs", "hypothesis_id", schema=S)
    op.drop_column("runs", "profile", schema=S)
