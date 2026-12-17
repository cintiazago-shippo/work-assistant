"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from work_assistant.modules.tasks.domain.context import ContextKind
from work_assistant.modules.tasks.domain.repos import LocalRepo, RepoUse, TaskRepo
from work_assistant.modules.tasks.domain.steps import Commit, PrSync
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

    async def done_between(self, start: datetime, end: datetime) -> Sequence[Task]:
        """Done tasks whose ``done_at`` is in ``[start, end)``, newest first (S3.5.2)."""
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
    """How a run of the task is doing; read when ``Agents.RunFinished`` arrives, and right
    after a step's run was queued (it may already have ended)."""

    succeeded: bool
    #: The structured output (planner: the plan draft, M3-D6).
    output: dict[str, object] | None = None
    #: Why it didn't succeed (failed, cancelled, interrupted).
    reason: str | None = None
    #: ``False`` while the run is queued, running or waiting (S3.5).
    finished: bool = True
    cancelled: bool = False
    cost_usd: float = 0.0
    #: The run's final message.
    summary: str | None = None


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

    async def start_implementer(
        self,
        *,
        task_id: str,
        title: str,
        instructions: str,
        repo: TaskRepo,
        branch: str,
        start_point: str | None,
        context: RunContext | None = None,
        reuse_of: str | None = None,
        resume: bool = False,
    ) -> str:
        """Queue an implementer run for a step (S3.5): on ``branch`` (made from
        ``start_point`` or the base branch, M3-D1/D2), or in the finished run ``reuse_of``'s
        worktree; with ``resume`` it continues that run's conversation (M3-D25). Raises
        ``InvariantViolation`` with code ``WORKSPACE_GONE`` when that worktree was removed."""
        ...

    async def send_message(self, run_id: str, text: str) -> None:
        """A follow-up for a working run (TSK-FR-08)."""
        ...

    async def cancel(self, run_id: str) -> None: ...

    async def discard(self, run_id: str) -> bool:
        """Remove a finished run's worktree (TSK-FR-14); ``True`` if it had one."""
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


# ----------------------------------------------------------------------------- draft PRs (S3.6)


@dataclass(frozen=True)
class BranchChanges:
    """What a step's branch adds on top of its base: the card's diff stat and commits."""

    diff_stat: str
    commits: tuple[Commit, ...]


@dataclass(frozen=True)
class OpenedPullRequest:
    number: int
    url: str


class PullRequests(Protocol):
    """Local git and my ``gh`` login (M3-D28): only called after I approved the one PR."""

    async def default_branch(self, repo_path: str) -> str: ...

    async def changes(self, repo_path: str, head: str, base: str) -> BranchChanges:
        """``base..head``: a step's base is a local ``wa/…`` branch (stacked) or the repo's
        base branch (``origin/<base>`` when fetched)."""
        ...

    async def open(
        self,
        repo_path: str,
        *,
        head: str,
        base: str,
        title: str,
        body: str,
        force_with_lease: bool = False,
    ) -> OpenedPullRequest:
        """``git push -u origin <head>``, then ``gh pr create --draft``; an open PR for
        ``head`` is reused. A rewritten branch is refused unless ``force_with_lease`` (my
        approval of the force-push card, M3-D33). Raises ``InvalidValue`` with git's or
        gh's reason."""
        ...

    async def rewritten(self, repo_path: str, head: str) -> bool:
        """The local branch no longer contains what was pushed (a rebase)."""
        ...

    async def retarget(self, repo_path: str, number: int, base: str) -> None:
        """``gh pr edit <number> --base <base>`` (M3-D32, after my approval)."""
        ...

    async def delete_branch(self, repo_path: str, branch: str) -> bool:
        """``git branch -d`` a merged local ``wa/…`` branch (M3-D34); ``False`` if git
        refuses (not merged locally) or it's gone."""
        ...


class PullRequestStatus(Protocol):
    """GitHub's view of an open PR (S3.7), read with my ``gh`` login."""

    async def read(self, url: str, at: datetime) -> PrSync: ...
