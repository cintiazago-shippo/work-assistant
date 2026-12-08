"""Integration tests run against a real Postgres given by ``WA_TEST_DATABASE_URL``.

Locally: ``make db-up`` (Docker) or ``.claude/skills/finish-slice/scripts/local-postgres.sh``.
In CI the variable is always set and ``WA_REQUIRE_DB=1`` turns a missing database into a
failure instead of a skip.
"""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import create_engine, text

from work_assistant.app.bootstrap import migration_sources_for
from work_assistant.app.module_registry import discover_installed, discover_modules
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.migrator import MigrationSource, upgrade_all

TEST_DB_URL = os.environ.get("WA_TEST_DATABASE_URL")
EXAMPLE_PACKAGE = "tests.support.modules"
JOB_TABLES = [
    "procrastinate_events",
    "procrastinate_periodic_defers",
    "procrastinate_jobs",
    "procrastinate_workers",
]


def all_migration_sources() -> list[MigrationSource]:
    """Core, the platform contexts, the real modules and the example module."""
    platform, features = discover_installed()
    return migration_sources_for(platform + features + discover_modules(EXAMPLE_PACKAGE))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    integration = [i for i in items if "tests/integration" in str(i.path)]
    if integration and not TEST_DB_URL and os.environ.get("WA_REQUIRE_DB") == "1":
        raise pytest.UsageError("WA_REQUIRE_DB=1 but WA_TEST_DATABASE_URL is not set")
    for item in integration:
        item.add_marker(pytest.mark.integration)
        if not TEST_DB_URL:
            item.add_marker(pytest.mark.skip(reason="WA_TEST_DATABASE_URL not set"))


@pytest.fixture(scope="session")
def database_url() -> str:
    if not TEST_DB_URL:
        pytest.fail("WA_TEST_DATABASE_URL not set")
    return TEST_DB_URL


@pytest.fixture(scope="session")
def migrated(database_url: str) -> str:
    """Fresh schemas, migrated to head once per test session."""
    sources = all_migration_sources()
    engine = create_engine(database_url)
    with engine.begin() as conn:
        for source in sources:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{source.schema}" CASCADE'))
    engine.dispose()
    upgrade_all(database_url, sources)
    return database_url


@pytest.fixture
async def db(migrated: str) -> AsyncIterator[Database]:
    """A database with every table emptied."""
    database = Database(migrated)
    tables = [
        f'"{t.schema}"."{t.name}"'
        for source in all_migration_sources()
        if source.metadata is not None
        for t in source.metadata.tables.values()
    ]
    tables += [f"core.{t}" for t in JOB_TABLES]
    async with database.engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield database
    await database.dispose()
