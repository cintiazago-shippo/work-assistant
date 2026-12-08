"""Per-schema migrations (specs/06 §Migrations)."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from tests.integration.conftest import all_migration_sources
from work_assistant.shared_kernel.infrastructure.migrator import (
    MigrationSource,
    include_name_for,
    upgrade_all,
)

SOURCES = all_migration_sources()


@pytest.mark.parametrize("source", SOURCES, ids=lambda s: s.schema)
def test_every_schema_has_its_own_version_table(migrated: str, source: MigrationSource) -> None:
    engine = create_engine(migrated)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names(schema=source.schema))
        version = conn.execute(
            text(f'SELECT version_num FROM "{source.schema}".alembic_version')  # noqa: S608
        ).scalar()
    engine.dispose()

    assert "alembic_version" in tables
    assert version is not None
    assert version.isdigit()


def test_core_has_the_outbox(migrated: str) -> None:
    engine = create_engine(migrated)
    with engine.connect() as conn:
        assert "outbox" in inspect(conn).get_table_names(schema="core")
    engine.dispose()


def test_upgrade_is_idempotent(migrated: str) -> None:
    upgrade_all(migrated, SOURCES)  # second run is a no-op


@pytest.mark.parametrize("source", SOURCES, ids=lambda s: s.schema)
def test_models_match_migrations(migrated: str, source: MigrationSource) -> None:
    """Fails when a table definition changed without a new migration."""
    assert source.metadata is not None
    engine = create_engine(migrated)
    with engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn,
            opts={
                "include_schemas": True,
                "include_name": include_name_for(source.schema),
                "compare_type": True,
            },
        )
        diff = compare_metadata(ctx, source.metadata)
    engine.dispose()

    assert diff == []
