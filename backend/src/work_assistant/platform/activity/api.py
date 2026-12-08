"""Public facade of the activity log: the only file feature modules may import from it.

Resolve it at runtime with ``core.facades().get(ACTIVITY_QUERIES)``; react to new entries
by subscribing to ``ActivityRecorded``.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from work_assistant.platform.activity.application.use_cases import ActivityView
from work_assistant.platform.activity.domain.entry import ActivityRecorded
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = ["ACTIVITY_QUERIES", "ActivityQueries", "ActivityRecorded", "ActivityView"]


class ActivityQueries(Protocol):
    async def entries(
        self, *, start: datetime, end: datetime, kinds: Sequence[str] = ()
    ) -> list[ActivityView]:
        """Entries that happened in ``[start, end)``, oldest first."""
        ...

    async def count_by_kind(
        self, *, start: datetime, end: datetime, kinds: Sequence[str] = ()
    ) -> dict[str, int]:
        """``{kind: count}`` for entries in ``[start, end)``; kinds with none are omitted."""
        ...


ACTIVITY_QUERIES = FacadeKey[ActivityQueries]("activity.queries")
