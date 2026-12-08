from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import ClassVar

import pytest

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId


class ThingId(EntityId):
    prefix = "thing"


@dataclass(frozen=True, kw_only=True)
class ThingRenamed(DomainEvent):
    event_type: ClassVar[str] = "Things.ThingRenamed"
    name: str


class Thing(AggregateRoot[ThingId]):
    def __init__(self, id: ThingId, name: str) -> None:  # noqa: A002
        super().__init__(id)
        self.name = name

    def rename(self, name: str, at: datetime) -> None:
        self.name = name
        self._record(ThingRenamed(aggregate_id=str(self.id), occurred_at=at, name=name))


NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def test_aggregates_with_same_id_are_equal() -> None:
    thing_id = ThingId.new()

    assert Thing(thing_id, "a") == Thing(thing_id, "b")
    assert Thing(ThingId.new(), "a") != Thing(ThingId.new(), "a")


def test_recorded_events_are_pulled_once() -> None:
    thing = Thing(ThingId.new(), "a")
    thing.rename("b", NOW)
    thing.rename("c", NOW)

    events = thing.pull_events()

    assert [e.name for e in events if isinstance(e, ThingRenamed)] == ["b", "c"]
    assert thing.pull_events() == []


def test_event_type_and_ids() -> None:
    event = ThingRenamed(aggregate_id="x", occurred_at=NOW, name="n")

    assert event.event_type == "Things.ThingRenamed"
    assert event.event_id.version == 7


def test_events_normalize_occurred_at_to_utc() -> None:
    sao_paulo = timezone(timedelta(hours=-3))
    event = ThingRenamed(
        aggregate_id="x", occurred_at=datetime(2026, 12, 8, 12, 0, tzinfo=sao_paulo), name="n"
    )

    assert event.occurred_at == NOW
    assert event.occurred_at.tzinfo == UTC


def test_events_reject_naive_datetimes() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ThingRenamed(aggregate_id="x", occurred_at=datetime(2026, 12, 8), name="n")
