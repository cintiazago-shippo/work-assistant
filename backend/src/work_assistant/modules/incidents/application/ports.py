"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from work_assistant.modules.incidents.domain.hypotheses import Hypothesis, HypothesisId
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.runs import InvestigationRun
from work_assistant.modules.incidents.domain.signals import Draft, Signal, SignalId
from work_assistant.modules.incidents.domain.sources import SourceRef
from work_assistant.modules.incidents.domain.timeline import (
    TimelineDraft,
    TimelineEntry,
    TimelineEntryId,
)
from work_assistant.shared_kernel.application.ports import UnitOfWork


class InvestigationRepository(Protocol):
    async def add(self, item: Investigation) -> None: ...

    async def get(self, item_id: InvestigationId) -> Investigation:
        """Raises ``NotFound``."""
        ...

    async def save(self, item: Investigation, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict``."""
        ...

    async def save_source_states(self, item: Investigation) -> None:
        """Only the sources' read states, onto the stored row, without a new version."""
        ...

    async def by_fix_task(self, task_id: str) -> Investigation | None: ...

    async def next_number(self) -> int:
        """1 + the highest number so far."""
        ...

    async def search(
        self, *, kinds: Sequence[str], severities: Sequence[str], statuses: Sequence[str]
    ) -> list[Investigation]:
        """Newest updated first; an empty filter means any."""
        ...


class IncidentsUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def investigations(self) -> InvestigationRepository: ...

    @property
    def signals(self) -> "SignalRepository": ...

    @property
    def hypotheses(self) -> "HypothesisRepository": ...

    @property
    def timeline(self) -> "TimelineRepository": ...

    @property
    def runs(self) -> "RunRepository": ...


class SignalRepository(Protocol):
    async def add(self, signal: Signal) -> None: ...

    async def get(self, signal_id: SignalId) -> Signal:
        """Raises ``NotFound``."""
        ...

    async def save(self, signal: Signal) -> None: ...

    async def remove(self, signal: Signal) -> None: ...

    async def for_investigation(self, investigation_id: str) -> list[Signal]:
        """Newest first (by its own time, else when it was added)."""
        ...

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        """The app-made signals of one source (re-reading replaces them)."""
        ...

    async def count(self, investigation_id: str) -> int: ...


class HypothesisRepository(Protocol):
    async def add(self, item: Hypothesis) -> None: ...

    async def get(self, hypothesis_id: HypothesisId) -> Hypothesis:
        """Raises ``NotFound``."""
        ...

    async def save(self, item: Hypothesis) -> None: ...

    async def for_investigation(self, investigation_id: str) -> list[Hypothesis]: ...

    async def count(self, investigation_id: str) -> int: ...


class TimelineRepository(Protocol):
    async def add(self, item: TimelineEntry) -> None: ...

    async def get(self, entry_id: TimelineEntryId) -> TimelineEntry:
        """Raises ``NotFound``."""
        ...

    async def save(self, item: TimelineEntry) -> None: ...

    async def remove(self, item: TimelineEntry) -> None: ...

    async def for_investigation(self, investigation_id: str) -> list[TimelineEntry]:
        """Oldest first."""
        ...

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        """A source's entries (collecting it again replaces them)."""
        ...

    async def count(self, investigation_id: str) -> int: ...


class RunRepository(Protocol):
    async def add(self, item: InvestigationRun) -> None: ...

    async def save(self, item: InvestigationRun) -> None: ...

    async def by_agent_run(self, agent_run_id: str) -> InvestigationRun | None: ...

    async def for_investigation(self, investigation_id: str) -> list[InvestigationRun]:
        """Newest first."""
        ...


# ----------------------------------------------------------------------------- the investigator


@dataclass(frozen=True, slots=True)
class Clone:
    """A git clone under the repos root (Tasks' ``LOCAL_REPOS``)."""

    path: str
    name: str
    base_branch: str
    remote: str | None = None


class LocalRepos(Protocol):
    async def list(self) -> list[Clone]: ...

    async def commit(self, path: str, sha: str | None) -> tuple[str | None, str | None]:
        """The commit to read: ``sha`` fetched when given (a deploy named it), else the
        default branch's head; and a note when ``sha`` couldn't be had."""
        ...


@dataclass(frozen=True, slots=True)
class ContextFile:
    name: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class AgentResult:
    status: str
    reason: str | None
    output: Mapping[str, Any] | None
    cost_usd: float | None
    #: Where a worktree run worked and on which branch (the reproducer, S6.5).
    workspace_path: str | None = None
    branch: str | None = None


class InvestigatorAgent(Protocol):
    """The ``incident-investigator`` profile through the agents platform (INC-FR-03)."""

    async def start(
        self,
        *,
        investigation_id: str,
        title: str,
        repo_path: str | None,
        commit: str | None,
        files: list[ContextFile],
        branch: str | None = None,
    ) -> str:
        """Its agent run id. Raises ``InvariantViolation`` when agents are off."""
        ...

    async def result(self, agent_run_id: str) -> AgentResult: ...


@dataclass(frozen=True, slots=True)
class CheckResult:
    """The app running a reproducer's test again (S6.5 P3); ``exit_code`` None: it couldn't
    run (not an allowed test runner, or out of time)."""

    exit_code: int | None
    output: str
    commit: str | None = None


class ReproChecker(Protocol):
    async def run(self, path: str, command: str) -> CheckResult: ...


# ----------------------------------------------------------------------------- the fix task


@dataclass(frozen=True, slots=True)
class FixTaskDraft:
    title: str
    description_md: str
    investigation_id: str
    note: str
    jira_key: str | None = None
    jira_url: str | None = None
    repo: Clone | None = None


@dataclass(frozen=True, slots=True)
class FixTaskRef:
    task_id: str
    title: str
    status: str
    existing: bool = False


class FixTasks(Protocol):
    """Tasks' ``FIX_TASKS`` facade (S6.4, INC-FR-07)."""

    async def create(self, draft: FixTaskDraft) -> FixTaskRef: ...

    async def status(self, task_id: str) -> FixTaskRef | None: ...

    async def add_note(self, task_id: str, note: str) -> None:
        """S6.5 Q3: the reproducer's test, added to a fix task made before it."""
        ...


# ----------------------------------------------------------------------------- reading sources


class SourceUnavailable(Exception):
    """The source couldn't be read; ``not_connected`` when its server isn't connected."""

    def __init__(self, reason: str, *, not_connected: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.not_connected = not_connected


@dataclass(frozen=True, slots=True)
class SourceRead:
    signals: list[Draft]
    #: What the source says the investigation is (P5): its title and severity.
    title: str | None = None
    severity: str | None = None
    #: Timeline events from the source (S6.3): deployments, reported / start times.
    timeline: list[TimelineDraft] = field(default_factory=list)


class SourceReader(Protocol):
    """Reads a source with read-only tools only (INC-NFR-02)."""

    async def read(self, source: SourceRef) -> SourceRead:
        """Its signals. Raises ``SourceUnavailable``."""
        ...

    async def preview(self, source: SourceRef) -> SourceRead:
        """Title and severity only (no signals), quickly. Raises ``SourceUnavailable``."""
        ...
