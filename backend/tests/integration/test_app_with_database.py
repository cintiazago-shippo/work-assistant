"""The app migrates on startup and reports database health."""

import httpx
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.migrator import core_migration_source


async def test_startup_migrates_and_health_reports_database_ok(migrated: str) -> None:
    app = create_app(
        Settings(session_token=SecretStr(TEST_TOKEN), database_url=migrated, log_json=False)
    )

    async with app.router.lifespan_context(app):
        async with app.state.db.engine.connect() as conn:
            version = (
                await conn.execute(text("SELECT version_num FROM core.alembic_version"))
            ).scalar()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://t",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        ) as client:
            body = (await client.get("/api/v1/health")).json()

    versions = core_migration_source().script_location / "versions"
    head = max(f.name[:4] for f in versions.glob("[0-9][0-9][0-9][0-9]_*.py"))
    assert version == head
    assert body == {"status": "ok", "version": body["version"], "database": "ok"}


async def test_health_reports_unavailable_database_as_degraded() -> None:
    app = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url="postgresql+psycopg://nobody@127.0.0.1:1/none",
            log_json=False,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as client:  # no lifespan: we only check the health probe
        body = (await client.get("/api/v1/health")).json()

    assert body["status"] == "degraded"
    assert body["database"] == "unavailable"
