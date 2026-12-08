"""Test helpers shared by every module's tests (fakes, not mocks)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo


class FixedClock:
    """A clock that only moves when told to."""

    def __init__(self, at: datetime | None = None, timezone: ZoneInfo | None = None) -> None:
        self._now = at or datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
        if self._now.tzinfo is None:
            raise ValueError("FixedClock needs a timezone-aware datetime")
        self._tz = timezone or ZoneInfo("America/Sao_Paulo")

    def now(self) -> datetime:
        return self._now.astimezone(UTC)

    def user_timezone(self) -> ZoneInfo:
        return self._tz

    def today(self) -> date:
        return self._now.astimezone(self._tz).date()

    def advance(self, delta: timedelta) -> None:
        self._now += delta

    def set(self, at: datetime) -> None:
        self._now = at
