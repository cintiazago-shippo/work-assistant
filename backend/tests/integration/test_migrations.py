"""Per-schema migrations (specs/06 §Migrations)."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from work_assistant.shared_kernel.infrastructure.migrator import (
    core_migration_source,
    include_name_for,
    upgrade_all,
)


def test_core_schema_has_outbox_and_its_own_version_table(migrated: str) -> None:
    engine = create_engine(migrated)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names(schema="core"))
        version = conn.execute(text("SELECT version_num FROM core.alembic_version")).scalar()
    engine.dispose()

    assert {"outbox", "alembic_version"} <= tables
    assert version == "0001"


def test_upgrade_is_idempotent(migrated: str) -> None:
    upgrade_all(migrated, [core_migration_source()])  # second run is a no-op


def test_models_match_migrations(migrated: str) -> None:
    """Fails when a table definition changed without a new migration."""
    source = core_migration_source()
    assert source.metadata is not None
    engine = create_engine(migrated)
    with engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn,
            opts={
                "include_schemas": True,
                "include_name": include_name_for("core"),
                "compare_type": True,
            },
        )
        diff = compare_metadata(ctx, source.metadata)
    engine.dispose()

    assert diff == []
