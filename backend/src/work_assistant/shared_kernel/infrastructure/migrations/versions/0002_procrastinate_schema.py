"""procrastinate job queue schema (v3.12.0) in core

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08 14:15:00

The SQL is vendored next to this file (copied from procrastinate 3.12.0) so this
migration never changes when the package is upgraded. To upgrade procrastinate, add a new
migration that runs the package's files in ``procrastinate/sql/migrations/`` between the
old and new versions, also vendored, with ``search_path`` set to ``core``.
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL = Path(__file__).with_name("0002_procrastinate_3_12_0_schema.sql")


def upgrade() -> None:
    # Raw psycopg cursor without parameters: the SQL contains `%`, `$$` blocks and `::`
    # casts that SQLAlchemy or psycopg would otherwise read as placeholders.
    cursor = op.get_bind().connection.dbapi_connection.cursor()  # type: ignore[union-attr]
    cursor.execute("SET LOCAL search_path TO core, public")
    cursor.execute(SQL.read_text())
    cursor.execute("SET LOCAL search_path TO DEFAULT")


def downgrade() -> None:
    bind = op.get_bind()
    for table in (
        "procrastinate_events",
        "procrastinate_periodic_defers",
        "procrastinate_jobs",
        "procrastinate_workers",
    ):
        bind.exec_driver_sql(f"DROP TABLE IF EXISTS core.{table} CASCADE")
    bind.exec_driver_sql(
        "DO $$ DECLARE r record; BEGIN "
        "FOR r IN SELECT p.oid::regprocedure AS f FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'core' AND p.proname LIKE 'procrastinate%' "
        "LOOP EXECUTE 'DROP FUNCTION ' || r.f || ' CASCADE'; END LOOP; "
        "FOR r IN SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
        "WHERE n.nspname = 'core' AND t.typname LIKE 'procrastinate%' AND t.typtype = 'e' "
        "LOOP EXECUTE 'DROP TYPE core.' || quote_ident(r.typname) || ' CASCADE'; END LOOP; END $$"
    )
