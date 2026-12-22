"""where a task came from (S6.4: an Incidents investigation's fix task)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22 15:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column("origin", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="tasks",
    )


def downgrade() -> None:
    op.drop_column("tasks", "origin", schema="tasks")
