"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from work_assistant.modules.tasks.domain.context import ContextKind
from work_assistant.modules.tasks.domain.repos import LocalRepo, RepoUse, TaskRepo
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


class RepoMemory(Protocol):
    """Which repos were picked for tasks of each Jira project (M3-D9)."""

    async def uses(self, project: str) -> dict[str, RepoUse]:
        """By repository path."""
        ...

    async def record(self, project: str, paths: Sequence[str], at: datetime) -> None:
        """One more use of each path for the project."""
        ...


class TasksUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def tasks(self) -> TaskRepository: ...

    @property
    def repo_memory(self) -> RepoMemory: ...


@dataclass(frozen=True)
class RepoScan:
    root: str
    #: False when the folder doesn't exist (nothing to suggest).
    root_exists: bool
    scanned_at: datetime
    repos: tuple[LocalRepo, ...]

    def find(self, path: str) -> LocalRepo | None:
        return next((r for r in self.repos if r.path == path), None)


class RepoScanner(Protocol):
    """Git repos under the repos root (D3), kept until refreshed."""

    async def scan(self, *, refresh: bool = False) -> RepoScan: ...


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


# ----------------------------------------------------------------------------- agent runs


@dataclass(frozen=True)
class FinishedRun:
    """How a run of the task ended, read when ``Agents.RunFinished`` arrives."""

    succeeded: bool
    #: The structured output (planner: the plan draft, M3-D6).
    output: dict[str, object] | None = None
    #: Why it didn't succeed (failed, cancelled, interrupted).
    reason: str | None = None


@dataclass(frozen=True)
class RunDocument:
    """One file in a run's context folder (S3.4b)."""

    file_name: str
    title: str
    kind: str
    source: str | None
    #: Characters for text, bytes for PDFs and images.
    size: int
    unit: str


@dataclass(frozen=True)
class RunContext:
    """A folder of documents prepared for one run; the agents platform takes it over."""

    folder: str
    documents: tuple[RunDocument, ...]


class AgentRuns(Protocol):
    """The agents platform as Tasks needs it (through ``agents/api.py``)."""

    async def start_planner(
        self,
        *,
        task_id: str,
        title: str,
        instructions: str,
        repos: Sequence[TaskRepo],
        context: RunContext | None = None,
    ) -> str:
        """Queue a planner run that reads ``repos`` (M3-D16) and the ``context`` documents
        (M3-D20). Returns the run's id."""
        ...

    async def finished(self, run_id: str) -> FinishedRun: ...


# ----------------------------------------------------------------------------- context (S3.4b)


@dataclass(frozen=True)
class ReadLink:
    title: str
    #: Markdown or plain text, as the source gives it.
    text: str


class LinkReader(Protocol):
    """Reads a context link through the integrations, read-only (M3-D21, M3-D22)."""

    async def read(self, url: str, kind: ContextKind) -> ReadLink:
        """Raises ``InvalidValue`` with why it can't be read (not found, needs a login,
        not connected, too little text...)."""
        ...


class ContextStore(Protocol):
    """Where a task's context files and the latest text of its links are kept
    (``~/.work-assistant/context/<task-id>/``)."""

    async def save(self, task_id: str, name: str, data: bytes) -> None: ...

    async def load(self, task_id: str, name: str) -> bytes:
        """Raises ``NotFound``."""
        ...

    async def delete(self, task_id: str, name: str) -> None: ...

    async def stage(self, files: Sequence[tuple[str, bytes | str]]) -> str:
        """A new folder with these ``(file name, content)``: copies of stored files (by
        stored name, ``str``) or new text (``bytes``). Returns its absolute path."""
        ...
