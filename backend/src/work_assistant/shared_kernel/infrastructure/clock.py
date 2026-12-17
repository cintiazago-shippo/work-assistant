from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo


class SystemClock:
    """Real clock. ``timezone`` comes from settings (the user's IANA timezone).

    ``offset_hours`` moves it, for end-to-end tests only (``WA_TEST_NOW_OFFSET`` with
    ``WA_ENV=test``): e.g. 24 makes the app live "tomorrow" to test the start of a day (S4.4).
    """

    def __init__(self, timezone: ZoneInfo, offset_hours: float = 0.0) -> None:
        self._tz = timezone
        self._offset = timedelta(hours=offset_hours)

    def now(self) -> datetime:
        return datetime.now(UTC) + self._offset

    def user_timezone(self) -> ZoneInfo:
        return self._tz

    def today(self) -> date:
        return self.now().astimezone(self._tz).date()
