"""Timestamps read from Postgres are UTC, whatever the server's timezone setting."""

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import text

from work_assistant.shared_kernel.infrastructure.db import Database


async def test_timestamps_come_back_in_utc(db: Database) -> None:
    sao_paulo = timezone(timedelta(hours=-3))
    written = datetime(2026, 12, 8, 12, 0, tzinfo=sao_paulo)

    async with db.engine.connect() as conn:
        read = await conn.scalar(text("SELECT CAST(:t AS timestamptz)"), {"t": written})

    assert read == written
    assert read.utcoffset() == timedelta(0)
    assert read.tzinfo is not None
    assert read.astimezone(UTC).hour == 15
