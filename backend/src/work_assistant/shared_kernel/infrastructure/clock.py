from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


class SystemClock:
    """Real clock. ``timezone`` comes from settings (the user's IANA timezone)."""

    def __init__(self, timezone: ZoneInfo) -> None:
        self._tz = timezone

    def now(self) -> datetime:
        return datetime.now(UTC)

    def user_timezone(self) -> ZoneInfo:
        return self._tz

    def today(self) -> date:
        return datetime.now(self._tz).date()
