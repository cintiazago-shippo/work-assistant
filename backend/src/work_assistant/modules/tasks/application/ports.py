"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

from work_assistant.modules.tasks.domain.task import Task, TaskId, TaskStatus
from work_assistant.shared_kernel.application.ports import UnitOfWork


class TaskRepository(Protocol):
    async def add(self, task: Task) -> None: ...

    async def get(self, task_id: TaskId) -> Task:
        """Raises ``NotFound``."""
        ...

    async def save(self, task: Task, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict`` if the task changed since it was read."""
        ...

    async def list(self, statuses: Collection[TaskStatus] | None = None) -> list[Task]:
        """Most recently updated first."""
        ...

    async def open_for_jira(self, key: str) -> Task | None:
        """A task for that ticket that isn't done or cancelled."""
        ...


class TasksUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def tasks(self) -> TaskRepository: ...


@dataclass(frozen=True)
class JiraTicket:
    """A Jira ticket as Tasks needs it (M3-D10)."""

    key: str
    url: str
    summary: str
    description_md: str | None
    status: str | None
    issue_type: str | None
    priority: str | None
    project: str | None
    parent_key: str | None
    labels: tuple[str, ...]
    components: tuple[str, ...]


class JiraTickets(Protocol):
    """Reads Jira (Atlassian MCP via the integrations facade). It never writes (M3-D11)."""

    async def ticket(self, key: str) -> JiraTicket:
        """Raises ``NotFound``, ``InvalidValue`` (not a key) or ``InvariantViolation`` (Jira
        isn't connected or failed)."""
        ...
