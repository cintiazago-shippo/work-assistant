"""Integration tests run against a real Postgres given by ``WA_TEST_DATABASE_URL``.

Locally: ``make db-up`` (Docker) or ``.claude/skills/finish-slice/scripts/local-postgres.sh``.
In CI the variable is always set and ``WA_REQUIRE_DB=1`` turns a missing database into a
failure instead of a skip.
"""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import create_engine, text

from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.migrator import (
    core_migration_source,
    upgrade_all,
)

TEST_DB_URL = os.environ.get("WA_TEST_DATABASE_URL")
OWNED_SCHEMAS = ["core"]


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
    engine = create_engine(database_url)
    with engine.begin() as conn:
        for schema in OWNED_SCHEMAS:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
    engine.dispose()
    upgrade_all(database_url, [core_migration_source()])
    return database_url


@pytest.fixture
async def db(migrated: str) -> AsyncIterator[Database]:
    database = Database(migrated)
    async with database.engine.begin() as conn:
        await conn.execute(text("TRUNCATE core.outbox RESTART IDENTITY"))
    yield database
    await database.dispose()
