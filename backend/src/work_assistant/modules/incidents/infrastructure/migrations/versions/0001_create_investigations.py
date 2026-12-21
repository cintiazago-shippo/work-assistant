"""create investigations (S6.1)

Revision ID: 0001
Revises:
Create Date: 2026-12-21 20:22:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("severity", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "sources", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("notes_md", sa.Text(), server_default="", nullable=False),
        sa.Column("root_cause_md", sa.Text(), nullable=True),
        sa.Column("root_cause_unknown", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigations")),
        sa.UniqueConstraint("number", name=op.f("uq_investigations_number")),
        schema="incidents",
    )
    op.create_index(
        "ix_incidents_investigations_updated_at",
        "investigations",
        ["updated_at"],
        unique=False,
        schema="incidents",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_incidents_investigations_updated_at", table_name="investigations", schema="incidents"
    )
    op.drop_table("investigations", schema="incidents")
