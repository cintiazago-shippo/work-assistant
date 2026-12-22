"""the fix task (S6.4)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22 15:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "incidents"


def upgrade() -> None:
    op.add_column(
        "investigations", sa.Column("fix_task_id", sa.String(length=80), nullable=True), schema=S
    )
    op.add_column(
        "investigations",
        sa.Column("fix_task_title", sa.String(length=200), nullable=True),
        schema=S,
    )
    op.add_column(
        "investigations",
        sa.Column("fix_task_done", sa.Boolean(), server_default="false", nullable=False),
        schema=S,
    )
    op.create_index(
        op.f("ix_incidents_investigations_fix_task_id"),
        "investigations",
        ["fix_task_id"],
        unique=False,
        schema=S,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_incidents_investigations_fix_task_id"), table_name="investigations", schema=S
    )
    op.drop_column("investigations", "fix_task_done", schema=S)
    op.drop_column("investigations", "fix_task_title", schema=S)
    op.drop_column("investigations", "fix_task_id", schema=S)
