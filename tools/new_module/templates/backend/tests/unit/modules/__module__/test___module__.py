"""{{label}}: domain rules and use cases with in-memory fakes (generated, extend it)."""

from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import pytest

from work_assistant.modules.{{module}}.application.ports import {{Entity}}Repository
from work_assistant.modules.{{module}}.application.use_cases import (
    Create{{Entity}},
    Create{{Entity}}Handler,
    Get{{Entity}}Handler,
    List{{Module}}Handler,
)
from work_assistant.modules.{{module}}.domain.{{entity}} import {{Entity}}, {{Entity}}Created, {{Entity}}Id
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def test_create_cleans_the_title_and_records_an_event() -> None:
    item = {{Entity}}.create(title="  Hello   world ", at=NOW)

    assert item.title == "Hello world"
    [event] = item.pull_events()
    assert isinstance(event, {{Entity}}Created)


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_invalid_titles_are_rejected(title: str) -> None:
    with pytest.raises(InvalidValue):
        {{Entity}}.create(title=title, at=NOW)


class FakeRepository:
    def __init__(self, uow: "FakeUow") -> None:
        self._uow = uow

    async def add(self, item: {{Entity}}) -> None:
        item.version = 1
        self._uow.store[item.id] = item
        self._uow.track(item)

    async def get(self, item_id: {{Entity}}Id) -> {{Entity}}:
        try:
            return self._uow.store[item_id]
        except KeyError:
            raise NotFound(str(item_id)) from None

    async def latest(self, limit: int) -> list[{{Entity}}]:
        items = sorted(self._uow.store.values(), key=lambda i: i.created_at, reverse=True)
        return items[:limit]


class FakeUow:
    """In-memory unit of work: records committed events instead of writing an outbox."""

    def __init__(self) -> None:
        self.store: dict[{{Entity}}Id, {{Entity}}] = {}
        self.committed_events: list[DomainEvent] = []
        self._tracked: list[AggregateRoot[Any]] = []

    async def __aenter__(self) -> Self:
        self._tracked = []
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._tracked = []

    @property
    def {{module}}(self) -> {{Entity}}Repository:
        return FakeRepository(self)

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self.committed_events.append(event)

    async def commit(self) -> None:
        for aggregate in self._tracked:
            self.committed_events.extend(aggregate.pull_events())

    async def rollback(self) -> None:
        pass


async def test_create_get_and_list() -> None:
    uow = FakeUow()
    clock = FixedClock(NOW)
    create = Create{{Entity}}Handler(lambda: uow, clock)
    created = await create(Create{{Entity}}(title="First"))

    assert await Get{{Entity}}Handler(lambda: uow)(created.id) == created
    assert [v.title for v in await List{{Module}}Handler(lambda: uow)()] == ["First"]
    assert [e.event_type for e in uow.committed_events] == ["{{Module}}.{{Entity}}Created"]


async def test_get_unknown_raises_not_found() -> None:
    with pytest.raises(NotFound):
        await Get{{Entity}}Handler(FakeUow)(str({{Entity}}Id.new()))
