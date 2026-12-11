"""Use cases of the activity log."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from work_assistant.platform.activity.application.ports import (
    ActivityFilter,
    ActivityUnitOfWork,
)
from work_assistant.platform.activity.domain.entry import ActivityEntry
from work_assistant.shared_kernel.application.pagination import Page, PageRequest
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityValue
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import WorkItemRef

type UowFactory = Callable[[], ActivityUnitOfWork]


@dataclass(frozen=True)
class ActivityView:
    """Read DTO, also returned to other modules through the facade (``api.py``)."""

    id: str
    kind: str
    item: WorkItemRef
    summary: str
    metadata: Mapping[str, ActivityValue]
    occurred_at: datetime
    recorded_at: datetime

    @staticmethod
    def of(entry: ActivityEntry) -> "ActivityView":
        return ActivityView(
            id=str(entry.id),
            kind=entry.kind,
            item=entry.item,
            summary=entry.summary,
            metadata=dict(entry.metadata),
            occurred_at=entry.occurred_at,
            recorded_at=entry.recorded_at,
        )


def _filter(start: datetime | None, end: datetime | None, kinds: Sequence[str]) -> ActivityFilter:
    for value in (start, end):
        if value is not None and value.tzinfo is None:
            raise InvalidValue("activity time bounds must be timezone-aware")
    if start is not None and end is not None and end <= start:
        raise InvalidValue("'to' must be after 'from'")
    return ActivityFilter(start=start, end=end, kinds=tuple(kinds))


# ------------------------------------------------------------------ event handlers


class RecordActivity:
    """Handles every committed ``ActivityEvent``. Idempotent: a redelivered event (same
    ``event_id``) is recorded once and emits ``Activity.ActivityRecorded`` once."""

    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, event: ActivityEvent) -> None:
        entry = ActivityEntry.record(event, at=self._clock.now())
        async with self._uow() as uow:
            await uow.activity.add(entry)
            await uow.commit()


@dataclass(frozen=True)
class LogActivity:
    summary: str
    link: str | None = None
    #: Default: now.
    happened_at: datetime | None = None
    source: str | None = None


class LogActivityHandler:
    """Log something by hand as ``activity.manual`` (M2-D18)."""

    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, cmd: LogActivity) -> ActivityView:
        now = self._clock.now()
        entry = ActivityEntry.manual(
            cmd.summary,
            happened_at=cmd.happened_at or now,
            at=now,
            link=cmd.link,
            source=cmd.source,
        )
        async with self._uow() as uow:
            await uow.activity.add(entry)
            await uow.commit()
        return ActivityView.of(entry)


# ------------------------------------------------------------------ queries


@dataclass(frozen=True)
class ListActivity:
    start: datetime | None = None
    end: datetime | None = None
    kinds: Sequence[str] = ()
    page: PageRequest = field(default_factory=PageRequest)


class ListActivityHandler:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def __call__(self, query: ListActivity) -> Page[ActivityView]:
        where = _filter(query.start, query.end, query.kinds)
        async with self._uow() as uow:
            page = await uow.activity.page(where, query.page)
        return Page([ActivityView.of(e) for e in page.items], page.next_cursor)


class ActivityQueriesService:
    """Implements the ``ActivityQueries`` facade (``api.py``) for other modules."""

    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def entries(
        self, *, start: datetime, end: datetime, kinds: Sequence[str] = ()
    ) -> list[ActivityView]:
        where = _filter(start, end, kinds)
        async with self._uow() as uow:
            return [ActivityView.of(e) for e in await uow.activity.all_in(where)]

    async def count_by_kind(
        self, *, start: datetime, end: datetime, kinds: Sequence[str] = ()
    ) -> dict[str, int]:
        where = _filter(start, end, kinds)
        async with self._uow() as uow:
            return await uow.activity.count_by_kind(where)
