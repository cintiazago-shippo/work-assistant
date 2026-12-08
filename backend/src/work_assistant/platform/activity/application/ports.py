"""Ports of the activity log."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from work_assistant.platform.activity.domain.entry import ActivityEntry
from work_assistant.shared_kernel.application.pagination import Page, PageRequest
from work_assistant.shared_kernel.application.ports import UnitOfWork


@dataclass(frozen=True, slots=True)
class ActivityFilter:
    """Entries whose ``occurred_at`` is in ``[start, end)``, optionally of some kinds."""

    start: datetime | None = None
    end: datetime | None = None
    kinds: Sequence[str] = ()


class ActivityRepository(Protocol):
    async def add(self, entry: ActivityEntry) -> bool:
        """Insert unless an entry for the same source event exists. True if inserted."""
        ...

    async def page(self, where: ActivityFilter, page: PageRequest) -> Page[ActivityEntry]:
        """Newest first."""
        ...

    async def all_in(self, where: ActivityFilter) -> list[ActivityEntry]:
        """Oldest first, unpaginated (for periods: a day, week or month)."""
        ...

    async def count_by_kind(self, where: ActivityFilter) -> dict[str, int]: ...


class ActivityUnitOfWork(UnitOfWork, Protocol):
    @property
    def activity(self) -> ActivityRepository: ...
