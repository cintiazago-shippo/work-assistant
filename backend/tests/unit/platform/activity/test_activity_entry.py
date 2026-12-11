from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import ClassVar

import pytest

from work_assistant.platform.activity.domain.entry import (
    MANUAL_KIND,
    MAX_SUMMARY,
    ActivityEntry,
    ActivityRecorded,
)
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import WorkItemRef

DONE_AT = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
LOGGED_AT = DONE_AT + timedelta(seconds=2)


@dataclass(frozen=True, kw_only=True)
class ThingDone(ActivityEvent):
    event_type: ClassVar[str] = "Things.ThingDone"
    title: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="things.thing_done",
            item=WorkItemRef("things", "thing", self.aggregate_id),
            summary=f"Done: {self.title}",
            metadata={"size": 3},
        )


def test_an_entry_describes_the_source_event_and_emits_activity_recorded() -> None:
    event = ThingDone(aggregate_id="thing_1", occurred_at=DONE_AT, title="Ship it")

    entry = ActivityEntry.record(event, at=LOGGED_AT)

    assert entry.kind == "things.thing_done"
    assert entry.item == WorkItemRef("things", "thing", "thing_1")
    assert entry.summary == "Done: Ship it"
    assert entry.metadata == {"size": 3}
    assert entry.source_event_id == event.event_id
    assert entry.source_event_type == "Things.ThingDone"
    assert (entry.occurred_at, entry.recorded_at) == (DONE_AT, LOGGED_AT)
    [recorded] = entry.pull_events()
    assert isinstance(recorded, ActivityRecorded)
    assert not isinstance(recorded, ActivityEvent)  # the log never feeds itself
    assert recorded.happened_at == DONE_AT
    assert recorded.occurred_at == LOGGED_AT
    assert recorded.kind == "things.thing_done"


def test_long_summaries_are_shortened_and_whitespace_collapsed() -> None:
    event = ThingDone(aggregate_id="t", occurred_at=DONE_AT, title="x" * 900)

    summary = ActivityEntry.record(event, at=LOGGED_AT).summary

    assert len(summary) == MAX_SUMMARY
    assert summary.endswith("…")
    assert (
        ActivityEntry.record(
            ThingDone(aggregate_id="t", occurred_at=DONE_AT, title="a\n  b"), at=LOGGED_AT
        ).summary
        == "Done: a b"
    )


# ------------------------------------------------------------------ manual (M2-D18)


def test_a_manual_entry_is_logged_with_its_link_and_source() -> None:
    entry = ActivityEntry.manual(
        "Pair session  with Ana",
        happened_at=DONE_AT,
        at=LOGGED_AT,
        link="https://github.com/goshippo/x/pull/1",
        source="mcp",
    )

    assert (entry.kind, entry.summary) == (MANUAL_KIND, "Pair session with Ana")
    assert entry.item == WorkItemRef("activity", "entry", str(entry.id))
    assert entry.metadata == {"link": "https://github.com/goshippo/x/pull/1", "source": "mcp"}
    assert (entry.occurred_at, entry.recorded_at) == (DONE_AT, LOGGED_AT)
    [recorded] = entry.pull_events()
    assert isinstance(recorded, ActivityRecorded)
    assert recorded.kind == MANUAL_KIND
    assert recorded.happened_at == DONE_AT


@pytest.mark.parametrize(
    ("summary", "happened_at", "link", "message"),
    [
        ("  ", DONE_AT, None, "say what you did"),
        ("x", LOGGED_AT + timedelta(minutes=1), None, "future"),
        ("x", DONE_AT.replace(tzinfo=None), None, "timezone-aware"),
        ("x", DONE_AT, "javascript:alert(1)", "http"),
    ],
)
def test_a_manual_entry_rejects_bad_input(
    summary: str, happened_at: datetime, link: str | None, message: str
) -> None:
    with pytest.raises(InvalidValue, match=message):
        ActivityEntry.manual(summary, happened_at=happened_at, at=LOGGED_AT, link=link)
