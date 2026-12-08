from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import (
    ExternalRef,
    ExternalSystem,
    Outcome,
    OutcomeKind,
    Period,
    PeriodKind,
    Tag,
    WorkItemRef,
)

days = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31))


# --------------------------------------------------------------------- Period


@given(day=days)
def test_week_runs_monday_to_sunday_and_contains_the_day(day: date) -> None:
    week = Period.containing(PeriodKind.WEEK, day)

    assert week.start.weekday() == 0
    assert week.end.weekday() == 6
    assert (week.end - week.start).days == 6
    assert week.contains(day)


@given(day=days)
def test_month_covers_the_whole_calendar_month(day: date) -> None:
    month = Period.containing(PeriodKind.MONTH, day)

    assert month.start == day.replace(day=1)
    assert (month.end + timedelta(days=1)).day == 1
    assert month.contains(day)


@given(day=days, kind=st.sampled_from(PeriodKind))
def test_next_and_previous_are_adjacent(day: date, kind: PeriodKind) -> None:
    period = Period.containing(kind, day)

    assert period.next().start == period.end + timedelta(days=1)
    assert period.previous().end == period.start - timedelta(days=1)
    assert period.next().previous() == period


def test_period_rejects_non_calendar_ranges() -> None:
    with pytest.raises(InvalidValue):
        Period(PeriodKind.WEEK, date(2026, 12, 8), date(2026, 12, 14))  # starts on Tuesday


def test_day_utc_bounds_follow_the_user_timezone() -> None:
    day = Period.containing(PeriodKind.DAY, date(2026, 12, 8))

    start, end = day.utc_bounds(ZoneInfo("America/Sao_Paulo"))

    assert start == datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 9, 3, 0, tzinfo=UTC)


# --------------------------------------------------------------------- references


def test_external_ref_validates_key_and_url() -> None:
    ref = ExternalRef(
        ExternalSystem.JIRA, "CET-123", "https://example.atlassian.net/browse/CET-123"
    )
    assert ref.key == "CET-123"

    with pytest.raises(InvalidValue):
        ExternalRef(ExternalSystem.JIRA, "  ")
    with pytest.raises(InvalidValue):
        ExternalRef(ExternalSystem.URL, "x", "javascript:alert(1)")


def test_work_item_ref_requires_snake_case_names() -> None:
    assert WorkItemRef("tasks", "task", "abc").module == "tasks"

    with pytest.raises(InvalidValue):
        WorkItemRef("Tasks", "task", "abc")
    with pytest.raises(InvalidValue):
        WorkItemRef("tasks", "task", "")


# --------------------------------------------------------------------- tags & outcomes


@given(raw=st.text(min_size=1, max_size=40).filter(lambda s: s.strip()))
def test_tags_are_normalized_and_idempotent(raw: str) -> None:
    tag = Tag(raw)

    assert tag.value == tag.value.lower()
    assert Tag(tag.value) == tag


def test_tag_rejects_empty_and_too_long() -> None:
    with pytest.raises(InvalidValue):
        Tag("   ")
    with pytest.raises(InvalidValue):
        Tag("x" * 51)


def test_outcome_requires_title_and_aware_datetime() -> None:
    now = datetime(2026, 12, 8, tzinfo=UTC)
    assert Outcome(OutcomeKind.PULL_REQUEST, "PR", now).kind is OutcomeKind.PULL_REQUEST

    with pytest.raises(InvalidValue):
        Outcome(OutcomeKind.DOCUMENT, " ", now)
    with pytest.raises(InvalidValue):
        Outcome(OutcomeKind.DOCUMENT, "doc", datetime(2026, 12, 8))
