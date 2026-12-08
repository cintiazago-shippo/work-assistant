"""Activity: what the user did, as seen by the activity log (specs/03-domain-model.md §3).

A module makes one of its events part of the log by extending ``ActivityEvent`` and
describing itself in ``activity()``. The activity context subscribes to ``ActivityEvent``,
so it never imports feature modules.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field

from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.values import WorkItemRef

type ActivityValue = str | int | float | bool | None

#: ``<module>.<what_happened>``, e.g. ``todos.todo_completed``.
ACTIVITY_KIND = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class ActivityRecord:
    """How an event appears in the activity log."""

    kind: str
    item: WorkItemRef
    summary: str
    #: Small, flat facts used by reports and goals (e.g. ``{"priority": "high"}``).
    metadata: Mapping[str, ActivityValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not ACTIVITY_KIND.match(self.kind):
            raise InvalidValue(
                f"activity kind must look like 'module.what_happened': {self.kind!r}"
            )
        if not self.summary.strip():
            raise InvalidValue("activity summary must not be empty")


@dataclass(frozen=True, kw_only=True)
class ActivityEvent(DomainEvent, ABC):
    """A domain event that is also something the user did."""

    @abstractmethod
    def activity(self) -> ActivityRecord:
        """Describe this event for the activity log."""
