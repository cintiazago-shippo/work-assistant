from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from work_assistant.shared_kernel.infrastructure.clock import SystemClock
from work_assistant.shared_kernel.testing import FixedClock


def test_fixed_clock_today_uses_user_timezone() -> None:
    # 01:00 UTC on Dec 9 is still Dec 8 in São Paulo (UTC-3)
    clock = FixedClock(datetime(2026, 12, 9, 1, 0, tzinfo=UTC), ZoneInfo("America/Sao_Paulo"))

    assert clock.today() == date(2026, 12, 8)
    clock.advance(timedelta(hours=3))
    assert clock.today() == date(2026, 12, 9)


def test_system_clock_returns_aware_utc() -> None:
    now = SystemClock(ZoneInfo("America/Sao_Paulo")).now()

    assert now.tzinfo == UTC
