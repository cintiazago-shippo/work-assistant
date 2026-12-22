"""Task aggregate (F3, 03 Domain): a piece of engineering work, usually a Jira ticket,
taken from idea to merged PR with agents. Pure Python: no frameworks, no I/O.

S3.1 holds the task, its Jira snapshot, status, outcomes and notes; S3.2 its repositories;
S3.4 the plan the planner proposes and I edit and approve; S3.5 the implementer's runs per
step (``StepRun``), the *Start all* chain and the acceptance checklist.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.modules.tasks.domain.context import (
    MAX_CONTEXT_DOCS,
    ContextDoc,
    ContextKind,
    LastRead,
)
from work_assistant.modules.tasks.domain.plan import ME, Plan, PlanDraft, build_plan
from work_assistant.modules.tasks.domain.repos import MAX_REPOS_PER_TASK, TaskRepo
from work_assistant.modules.tasks.domain.steps import (
    CiState,
    PrState,
    PrStatus,
    PrSync,
    PullRequestProposal,
    StepRun,
    StepStatus,
    step_branch,
)
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import (
    ExternalRef,
    ExternalSystem,
    Outcome,
    OutcomeKind,
    WorkItemRef,
)

MAX_TITLE = 200
MAX_DESCRIPTION = 50_000
MAX_NOTES = 50_000
MAX_OUTCOMES = 100


class TaskId(EntityId):
    prefix = "task"


class TaskStatus(StrEnum):
    BACKLOG = "backlog"
    PLANNING = "planning"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    DONE = "done"
    CANCELLED = "cancelled"

    @property
    def is_closed(self) -> bool:
        return self in (TaskStatus.DONE, TaskStatus.CANCELLED)


class OutcomeSource(StrEnum):
    #: Added by hand in the Outcomes tab.
    ME = "me"
    #: Found in an agent run (a PR it opened, S3.6).
    AGENT = "agent"


@dataclass(frozen=True, slots=True)
class JiraSnapshot:
    """What the ticket said when the task was created (M3-D10). Read-only: the app never
    writes to Jira (M3-D11)."""

    key: str
    url: str
    status: str | None = None
    issue_type: str | None = None
    priority: str | None = None
    project: str | None = None
    parent_key: str | None = None
    labels: tuple[str, ...] = ()
    components: tuple[str, ...] = ()

    def ref(self) -> ExternalRef:
        return ExternalRef(ExternalSystem.JIRA, self.key, self.url)


@dataclass(frozen=True, slots=True)
class TaskOutcome:
    id: str
    outcome: Outcome
    source: OutcomeSource = OutcomeSource.ME
    #: The agent run that produced it, when ``source`` is ``agent``.
    run_id: str | None = None
    #: The plan step it came from (S3.6: its draft PR, its summary).
    step: int | None = None


# ----------------------------------------------------------------------------- events


def _item(task_id: str) -> WorkItemRef:
    return WorkItemRef("tasks", "task", task_id)


@dataclass(frozen=True, kw_only=True)
class TaskCreated(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.TaskCreated"
    title: str
    jira_key: str | None = None

    def activity(self) -> ActivityRecord:
        prefix = f"{self.jira_key} " if self.jira_key else ""
        metadata = {"jira_key": self.jira_key} if self.jira_key else {}
        return ActivityRecord(
            "tasks.task_created",
            _item(self.aggregate_id),
            f"New task {prefix}{self.title}",
            metadata,
        )


@dataclass(frozen=True, kw_only=True)
class TaskEdited(DomainEvent):
    event_type: ClassVar[str] = "Tasks.TaskEdited"


@dataclass(frozen=True, kw_only=True)
class TaskStatusChanged(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.TaskStatusChanged"
    title: str
    previous: TaskStatus
    status: TaskStatus

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.status_changed",
            _item(self.aggregate_id),
            f"{self.title}: {self.previous.value} → {self.status.value}",
            {"previous": self.previous.value, "status": self.status.value},
        )


@dataclass(frozen=True, kw_only=True)
class OutcomeAdded(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.OutcomeAdded"
    task_title: str
    outcome_id: str
    kind: OutcomeKind
    title: str
    url: str | None = None

    def activity(self) -> ActivityRecord:
        metadata = {"outcome_kind": self.kind.value, **({"url": self.url} if self.url else {})}
        return ActivityRecord(
            "tasks.outcome_added",
            _item(self.aggregate_id),
            f"{self.task_title}: {self.title}",
            metadata,
        )


@dataclass(frozen=True, kw_only=True)
class TaskReposChanged(DomainEvent):
    """The repositories a task works in (TSK-FR-02)."""

    event_type: ClassVar[str] = "Tasks.TaskReposChanged"
    paths: tuple[str, ...]
    #: The Jira project, so the repos can be remembered for it (M3-D9).
    project: str | None = None


@dataclass(frozen=True, kw_only=True)
class OutcomeRemoved(DomainEvent):
    event_type: ClassVar[str] = "Tasks.OutcomeRemoved"
    outcome_id: str


@dataclass(frozen=True, kw_only=True)
class PlanningStarted(DomainEvent):
    """The planner was started for the task (TSK-FR-03)."""

    event_type: ClassVar[str] = "Tasks.PlanningStarted"
    run_id: str


def _label(title: str, jira_key: str | None) -> str:
    return jira_key or title


@dataclass(frozen=True, kw_only=True)
class PlanProposed(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.PlanProposed"
    title: str
    jira_key: str | None = None
    plan_version: int
    steps: int
    run_id: str

    def activity(self) -> ActivityRecord:
        steps = f"{self.steps} step{'s' if self.steps != 1 else ''}"
        return ActivityRecord(
            "tasks.plan_proposed",
            _item(self.aggregate_id),
            f"Plan ready for {_label(self.title, self.jira_key)} ({steps})",
            {"plan_version": self.plan_version, "steps": self.steps, "run_id": self.run_id},
        )


@dataclass(frozen=True, kw_only=True)
class PlanningFailed(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.PlanningFailed"
    title: str
    jira_key: str | None = None
    run_id: str
    reason: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.planning_failed",
            _item(self.aggregate_id),
            f"Planning failed: {_label(self.title, self.jira_key)} — {self.reason}",
            {"run_id": self.run_id},
        )


@dataclass(frozen=True, kw_only=True)
class PlanEdited(DomainEvent):
    event_type: ClassVar[str] = "Tasks.PlanEdited"
    plan_version: int


@dataclass(frozen=True, kw_only=True)
class PlanApproved(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.PlanApproved"
    title: str
    jira_key: str | None = None
    plan_version: int

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.plan_approved",
            _item(self.aggregate_id),
            f"Plan approved: {_label(self.title, self.jira_key)}",
            {"plan_version": self.plan_version},
        )


@dataclass(frozen=True, kw_only=True)
class ContextAdded(DomainEvent):
    """A link or file the task's agents can read (TSK-FR-15)."""

    event_type: ClassVar[str] = "Tasks.ContextAdded"
    doc_id: str
    kind: ContextKind
    title: str


@dataclass(frozen=True, kw_only=True)
class ContextRemoved(DomainEvent):
    event_type: ClassVar[str] = "Tasks.ContextRemoved"
    doc_id: str


@dataclass(frozen=True, kw_only=True)
class StepStarted(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.StepStarted"
    title: str
    jira_key: str | None = None
    n: int
    step_title: str
    run_id: str
    branch: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.step_started",
            _item(self.aggregate_id),
            f"Step {self.n} started: {_label(self.title, self.jira_key)} — {self.step_title}",
            {"n": self.n, "run_id": self.run_id, "branch": self.branch},
        )


@dataclass(frozen=True, kw_only=True)
class StepFinished(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.StepFinished"
    title: str
    jira_key: str | None = None
    n: int
    status: StepStatus
    run_id: str
    reason: str | None = None

    def activity(self) -> ActivityRecord:
        what = {StepStatus.DONE: "done", StepStatus.FAILED: "failed"}.get(
            self.status, str(self.status)
        )
        tail = f": {self.reason}" if self.reason and self.status is not StepStatus.DONE else ""
        return ActivityRecord(
            "tasks.step_finished",
            _item(self.aggregate_id),
            f"Step {self.n} {what}: {_label(self.title, self.jira_key)}{tail}",
            {"n": self.n, "status": self.status.value, "run_id": self.run_id},
        )


@dataclass(frozen=True, kw_only=True)
class StepsStopped(ActivityEvent):
    """A *Start all* chain stopped (M3-D24): a step failed or was cancelled, or I stopped it."""

    event_type: ClassVar[str] = "Tasks.StepsStopped"
    title: str
    jira_key: str | None = None
    reason: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.steps_stopped",
            _item(self.aggregate_id),
            f"{_label(self.title, self.jira_key)}: {self.reason}",
            {},
        )


@dataclass(frozen=True, kw_only=True)
class StepsQueued(DomainEvent):
    """*Start all* (M3-D24): these steps start one after another."""

    event_type: ClassVar[str] = "Tasks.StepsQueued"
    steps: tuple[int, ...]


@dataclass(frozen=True, kw_only=True)
class StepWaiting(DomainEvent):
    """A step's run waits for my approval (``waiting``), or works again."""

    event_type: ClassVar[str] = "Tasks.StepWaiting"
    n: int
    waiting: bool


@dataclass(frozen=True, kw_only=True)
class CriterionTicked(DomainEvent):
    event_type: ClassVar[str] = "Tasks.CriterionTicked"
    index: int
    checked: bool


@dataclass(frozen=True, kw_only=True)
class PullRequestProposed(DomainEvent):
    """A done step's draft PR waits for my approval (M3-D28/D29)."""

    event_type: ClassVar[str] = "Tasks.PullRequestProposed"
    n: int
    head: str
    base: str


@dataclass(frozen=True, kw_only=True)
class PullRequestChanged(DomainEvent):
    """Not now, opening, or failed: the card's state (no activity)."""

    event_type: ClassVar[str] = "Tasks.PullRequestChanged"
    n: int
    status: PrStatus


@dataclass(frozen=True, kw_only=True)
class PullRequestOpened(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.PullRequestOpened"
    title: str
    jira_key: str | None = None
    n: int
    number: int
    url: str
    base: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.pull_request_opened",
            _item(self.aggregate_id),
            f"Draft PR #{self.number} opened: {_label(self.title, self.jira_key)} step {self.n}",
            {"n": self.n, "number": self.number, "url": self.url, "base": self.base},
        )


@dataclass(frozen=True, kw_only=True)
class OutcomeChanged(DomainEvent):
    """An agent's outcome got newer content (a step's summary, M3-D31)."""

    event_type: ClassVar[str] = "Tasks.OutcomeChanged"
    outcome_id: str


@dataclass(frozen=True, kw_only=True)
class PullRequestMerged(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.PullRequestMerged"
    title: str
    jira_key: str | None = None
    n: int
    number: int

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.pull_request_merged",
            _item(self.aggregate_id),
            f"PR #{self.number} merged: {_label(self.title, self.jira_key)} step {self.n}",
            {"n": self.n, "number": self.number},
        )


@dataclass(frozen=True, kw_only=True)
class CiFailing(ActivityEvent):
    event_type: ClassVar[str] = "Tasks.CiFailing"
    title: str
    jira_key: str | None = None
    n: int
    number: int

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            "tasks.ci_failing",
            _item(self.aggregate_id),
            f"CI failing on #{self.number}: {_label(self.title, self.jira_key)} step {self.n}",
            {"n": self.n, "number": self.number},
        )


@dataclass(frozen=True, kw_only=True)
class PullRequestsSynced(DomainEvent):
    """A sync ran (S3.7): when, and why it couldn't reach GitHub."""

    event_type: ClassVar[str] = "Tasks.PullRequestsSynced"
    error: str | None = None


@dataclass(frozen=True, kw_only=True)
class TaskCleanedUp(ActivityEvent):
    """Its worktrees and merged local branches were removed (TSK-FR-14, M3-D34)."""

    event_type: ClassVar[str] = "Tasks.TaskCleanedUp"
    title: str
    jira_key: str | None = None
    worktrees: int
    branches: tuple[str, ...]

    def activity(self) -> ActivityRecord:
        w = f"{self.worktrees} worktree{'s' if self.worktrees != 1 else ''}"
        b = f"{len(self.branches)} branch{'es' if len(self.branches) != 1 else ''}"
        return ActivityRecord(
            "tasks.cleaned_up",
            _item(self.aggregate_id),
            f"Cleaned up {_label(self.title, self.jira_key)}: {w}, {b}",
            {"worktrees": self.worktrees, "branches": ", ".join(self.branches)},
        )


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    TaskCreated,
    TaskEdited,
    TaskStatusChanged,
    OutcomeAdded,
    OutcomeRemoved,
    TaskReposChanged,
    PlanningStarted,
    PlanProposed,
    PlanningFailed,
    PlanEdited,
    PlanApproved,
    ContextAdded,
    ContextRemoved,
    StepStarted,
    StepFinished,
    StepsStopped,
    StepsQueued,
    StepWaiting,
    CriterionTicked,
    PullRequestProposed,
    PullRequestChanged,
    PullRequestOpened,
    OutcomeChanged,
    PullRequestMerged,
    CiFailing,
    PullRequestsSynced,
    TaskCleanedUp,
)


# ----------------------------------------------------------------------------- rules


def clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidValue("title must not be empty")
    if len(cleaned) > MAX_TITLE:
        raise InvalidValue(f"title must be at most {MAX_TITLE} characters")
    return cleaned


def _clean_text(text: str | None, limit: int, what: str) -> str:
    text = (text or "").strip()
    if len(text) > limit:
        raise InvalidValue(f"{what} must be at most {limit} characters")
    return text


def _url(url: str | None) -> str | None:
    url = (url or "").strip() or None
    if url is not None and not url.startswith(("https://", "http://")):
        raise InvalidValue("link must be an http(s) URL")
    return url


def _system(url: str | None) -> ExternalSystem:
    if url and "github.com" in url:
        return ExternalSystem.GITHUB
    if url and "atlassian.net/wiki" in url:
        return ExternalSystem.CONFLUENCE
    if url and "atlassian.net" in url:
        return ExternalSystem.JIRA
    return ExternalSystem.URL


# ----------------------------------------------------------------------------- aggregate


class Task(AggregateRoot[TaskId]):
    def __init__(
        self,
        id: TaskId,  # noqa: A002
        *,
        title: str,
        status: TaskStatus,
        created_at: datetime,
        updated_at: datetime,
        description_md: str = "",
        notes_md: str = "",
        jira: JiraSnapshot | None = None,
        outcomes: tuple[TaskOutcome, ...] = (),
        repos: tuple[TaskRepo, ...] = (),
        active_run_ids: tuple[str, ...] = (),
        plan: Plan | None = None,
        planner_run_id: str | None = None,
        planning_error: str | None = None,
        context: tuple[ContextDoc, ...] = (),
        steps: tuple[StepRun, ...] = (),
        step_queue: tuple[int, ...] = (),
        queue_context_ids: tuple[str, ...] | None = None,
        prs_synced_at: datetime | None = None,
        prs_sync_error: str | None = None,
        done_hint_dismissed: bool = False,
        cleaned_up_at: datetime | None = None,
        done_at: datetime | None = None,
        origin: WorkItemRef | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        #: Where the task came from in another module (S6.4: an Incidents investigation).
        self.origin = origin
        self.title = title
        self.status = status
        self.created_at = created_at
        self.updated_at = updated_at
        self.description_md = description_md
        self.notes_md = notes_md
        self.jira = jira
        self.outcomes = outcomes
        self.repos = repos
        #: Agent runs of this task still queued or running (filled from S3.4 on).
        self.active_run_ids = active_run_ids
        #: The latest plan (S3.4); ``None`` until the planner first proposes one.
        self.plan = plan
        #: The planner run working now, if any.
        self.planner_run_id = planner_run_id
        #: Why the last planner run gave no plan (cleared by the next run or plan).
        self.planning_error = planning_error
        #: Links and files its agent runs can read (S3.4b).
        self.context = context
        #: The approved plan's steps that have started (S3.5), by step number.
        self.steps = steps
        #: *Start all* (M3-D24): the steps still to start, in order, one after another, and
        #: the context documents chosen for them (``None``: all).
        self.step_queue = step_queue
        self.queue_context_ids = queue_context_ids
        #: PR sync (S3.7, M3-D4): last run and why it couldn't reach GitHub.
        self.prs_synced_at = prs_synced_at
        self.prs_sync_error = prs_sync_error
        #: *Not yet* on "All PRs merged — mark done?" (until a PR changes, M3-D5).
        self.done_hint_dismissed = done_hint_dismissed
        #: When its worktrees and merged branches were removed (TSK-FR-14).
        self.cleaned_up_at = cleaned_up_at
        #: When it last moved to Done (Impact counts tasks done in a period, S3.5.2).
        self.done_at = done_at

    @classmethod
    def create(
        cls,
        *,
        title: str,
        at: datetime,
        description_md: str | None = None,
        jira: JiraSnapshot | None = None,
        origin: WorkItemRef | None = None,
    ) -> "Task":
        task = cls(
            TaskId.new(),
            title=clean_title(title),
            status=TaskStatus.BACKLOG,
            created_at=at,
            updated_at=at,
            description_md=_clean_text(description_md, MAX_DESCRIPTION, "description"),
            jira=jira,
            origin=origin,
        )
        task._record(
            TaskCreated(
                aggregate_id=str(task.id),
                occurred_at=at,
                title=task.title,
                jira_key=jira.key if jira else None,
            )
        )
        return task

    # ------------------------------------------------------------------ changes

    def edit(
        self,
        *,
        at: datetime,
        title: str | None = None,
        description_md: str | None = None,
        notes_md: str | None = None,
    ) -> None:
        changed = False
        if title is not None and (new := clean_title(title)) != self.title:
            self.title, changed = new, True
        if description_md is not None:
            new = _clean_text(description_md, MAX_DESCRIPTION, "description")
            if new != self.description_md:
                self.description_md, changed = new, True
        if notes_md is not None:
            new = _clean_text(notes_md, MAX_NOTES, "notes")
            if new != self.notes_md:
                self.notes_md, changed = new, True
        if changed:
            self.updated_at = at
            self._record(TaskEdited(aggregate_id=str(self.id), occurred_at=at))

    def link_origin(self, origin: WorkItemRef, *, note: str, at: datetime) -> None:
        """An investigation's fix is this existing task (S6.4, your answer Q1): the note goes
        on its notes; the origin is set when it has none."""
        self.add_note(note, at=at)
        if self.origin is None:
            self.origin = origin
            self.updated_at = at
            self._record(TaskEdited(aggregate_id=str(self.id), occurred_at=at))

    def add_note(self, note: str, *, at: datetime) -> None:
        """A note appended to the task's notes (S6.4, S6.5), keeping the latest
        ``MAX_NOTES`` characters."""
        notes = f"{self.notes_md}\n\n{note}".strip() if self.notes_md else note.strip()
        self.edit(at=at, notes_md=notes[-MAX_NOTES:])

    def set_repos(self, repos: Sequence[TaskRepo], at: datetime) -> None:
        """The repositories the task works in, in order (TSK-FR-02): each once, at most
        five. Changing them while an agent run is active is refused."""
        paths = [r.path for r in repos]
        if len(set(paths)) != len(paths):
            raise InvalidValue("each repository can be added once")
        if len(repos) > MAX_REPOS_PER_TASK:
            raise InvalidValue(f"a task works in at most {MAX_REPOS_PER_TASK} repositories")
        if tuple(repos) == self.repos:
            return
        if self.active_run_ids:
            raise InvariantViolation(
                "an agent run of this task is still running: wait for it before changing"
                " repositories",
                code="TASK_RUN_ACTIVE",
            )
        self.repos, self.updated_at = tuple(repos), at
        self._record(
            TaskReposChanged(
                aggregate_id=str(self.id),
                occurred_at=at,
                paths=tuple(paths),
                project=self.jira.project if self.jira else None,
            )
        )

    def move_to(self, status: TaskStatus, at: datetime) -> None:
        """Any status can follow any other (I steer the board); a task can't be done while
        one of its agent runs is still active (03 invariant)."""
        if status is self.status:
            return
        if status is TaskStatus.DONE and self.active_run_ids:
            raise InvariantViolation(
                "an agent run of this task is still running: cancel it or wait for it first",
                code="TASK_RUN_ACTIVE",
            )
        previous, self.status, self.updated_at = self.status, status, at
        self.done_at = at if status is TaskStatus.DONE else None
        self._record(
            TaskStatusChanged(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                previous=previous,
                status=status,
            )
        )

    # ------------------------------------------------------------------ plan (S3.4)

    @property
    def jira_key(self) -> str | None:
        return self.jira.key if self.jira else None

    def check_can_plan(self) -> None:
        """Before starting the planner: a repo to read and no planner already working."""
        if not self.repos:
            raise InvariantViolation("pick the task's repositories first", code="TASK_NO_REPOS")
        if self.planner_run_id is not None:
            raise InvariantViolation(
                "the planner is already working on this task", code="TASK_PLANNING"
            )
        self._check_plan_open()

    def planning_started(self, run_id: str, at: datetime) -> None:
        """The planner run was queued; the task moves from Backlog to Planning."""
        self.check_can_plan()
        self.planner_run_id, self.planning_error = run_id, None
        self.active_run_ids = (*self.active_run_ids, run_id)
        self.updated_at = at
        self._record(PlanningStarted(aggregate_id=str(self.id), occurred_at=at, run_id=run_id))
        if self.status is TaskStatus.BACKLOG:
            self.move_to(TaskStatus.PLANNING, at)

    def run_finished(
        self,
        run_id: str,
        at: datetime,
        *,
        draft: PlanDraft | None = None,
        failure: str | None = None,
    ) -> None:
        """One of the task's agent runs ended. For the planner: its draft becomes the plan
        (``PlanProposed``), or the plan stays as it was (``PlanningFailed``). Idempotent:
        a run already handled changes nothing."""
        if run_id not in self.active_run_ids and run_id != self.planner_run_id:
            return
        self.active_run_ids = tuple(r for r in self.active_run_ids if r != run_id)
        self.updated_at = at
        if run_id != self.planner_run_id:
            return
        self.planner_run_id = None
        if draft is not None and failure is None:
            try:
                plan = build_plan(
                    draft, self.repos, version=self._next_version(), source=run_id, at=at
                )
            except InvalidValue as invalid:
                failure = f"the plan isn't usable: {invalid}"
            else:
                self.plan = plan
                self.planning_error = None
                self._record(
                    PlanProposed(
                        aggregate_id=str(self.id),
                        occurred_at=at,
                        title=self.title,
                        jira_key=self.jira_key,
                        plan_version=plan.version,
                        steps=len(plan.steps),
                        run_id=run_id,
                    )
                )
                return
        self.planning_error = (failure or "the planner returned no plan")[:500]
        self._record(
            PlanningFailed(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                jira_key=self.jira_key,
                run_id=run_id,
                reason=self.planning_error,
            )
        )

    def edit_plan(self, draft: PlanDraft, at: datetime) -> None:
        """My edit: a new plan version, which needs approving again (S3.4)."""
        if self.plan is None:
            raise InvariantViolation("there is no plan to edit yet", code="TASK_NO_PLAN")
        self._check_not_planning()
        self._check_plan_open()
        plan = build_plan(draft, self.repos, version=self._next_version(), source=ME, at=at)
        if plan.same_content(self.plan):
            return
        self.plan, self.updated_at = plan, at
        self._record(
            PlanEdited(aggregate_id=str(self.id), occurred_at=at, plan_version=plan.version)
        )

    def approve_plan(self, at: datetime) -> None:
        """The task stays where it is (M3-D19): steps start it in S3.5."""
        if self.plan is None:
            raise InvariantViolation("there is no plan to approve yet", code="TASK_NO_PLAN")
        self._check_not_planning()
        if self.plan.approved:
            return
        self.plan, self.updated_at = self.plan.approve(at), at
        self._record(
            PlanApproved(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                jira_key=self.jira_key,
                plan_version=self.plan.version,
            )
        )

    def _next_version(self) -> int:
        return (self.plan.version if self.plan else 0) + 1

    def _check_not_planning(self) -> None:
        if self.planner_run_id is not None:
            raise InvariantViolation(
                "the planner is working on a new plan: wait for it or cancel it",
                code="TASK_PLANNING",
            )

    def _check_plan_open(self) -> None:
        """Once a step has started (S3.5) the plan is fixed."""
        if self.steps:
            raise InvariantViolation(
                "a step has started, so the plan can't change any more", code="PLAN_LOCKED"
            )

    def tick_criterion(self, index: int, checked: bool, at: datetime) -> None:
        """The acceptance checklist on the Progress tab (TSK-FR-05), ticked by hand."""
        if self.plan is None:
            raise InvariantViolation("there is no plan yet", code="TASK_NO_PLAN")
        if not 0 <= index < len(self.plan.acceptance_criteria):
            raise NotFound(f"the plan has no acceptance criterion {index}")
        ticked = set(self.plan.checked)
        if checked:
            ticked.add(index)
        else:
            ticked.discard(index)
        new = tuple(sorted(ticked))
        if new == self.plan.checked:
            return
        self.plan = replace(self.plan, checked=new)
        self.updated_at = at
        self._record(
            CriterionTicked(aggregate_id=str(self.id), occurred_at=at, index=index, checked=checked)
        )

    # ------------------------------------------------------------------ steps (S3.5)

    def step_run(self, n: int) -> StepRun | None:
        return next((s for s in self.steps if s.n == n), None)

    def step_for_run(self, run_id: str) -> StepRun | None:
        return next((s for s in self.steps if run_id in s.run_ids), None)

    def step_status(self, n: int) -> StepStatus:
        run = self.step_run(n)
        if run is not None:
            return run.status
        return StepStatus.QUEUED if n in self.step_queue else StepStatus.NOT_STARTED

    def check_can_start_step(self, n: int) -> tuple[str, str | None]:
        """``(branch, start point)`` for step ``n`` (M3-D1, D2), or why it can't start: the
        plan must be approved, the step idle, and the latest earlier step in the same repo
        done (its branch is the start point; none: the base branch)."""
        plan = self.plan
        if plan is None or not plan.approved:
            raise InvariantViolation(
                "approve the plan before starting its steps", code="PLAN_NOT_APPROVED"
            )
        self._check_not_planning()
        if not 1 <= n <= len(plan.steps):
            raise NotFound(f"the plan has no step {n}")
        current = self.step_run(n)
        if current is not None and current.status.is_active:
            raise InvariantViolation(f"step {n} is already running", code="STEP_RUNNING")
        if self.status.is_closed:
            raise InvariantViolation(f"this task is {self.status}", code="TASK_CLOSED")
        step = plan.steps[n - 1]
        earlier = [s for s in plan.steps[: n - 1] if s.repo_path == step.repo_path]
        start_point = None
        if earlier:
            before = earlier[-1]
            run = self.step_run(before.n)
            if run is None or run.status is not StepStatus.DONE:
                raise InvariantViolation(
                    f"step {before.n} isn't done yet: step {n} starts from its branch",
                    code="STEP_NOT_READY",
                )
            start_point = run.branch
        if current is not None:
            return current.branch, current.start_point
        branch = step_branch(n=n, title=step.title, jira_key=self.jira_key, task_id=str(self.id))
        return branch, start_point

    def step_started(self, n: int, run_id: str, at: datetime) -> None:
        """Step ``n``'s run was queued (a first run, a re-run or a follow-up). The first
        step to start moves the task to In progress (M3-D19)."""
        current = self.step_run(n)
        if current is None:
            branch, start_point = self.check_can_start_step(n)
            current = StepRun(n, branch, start_point, StepStatus.NOT_STARTED)
        self.steps = tuple(
            sorted((*(s for s in self.steps if s.n != n), current.started(run_id, at)),
                   key=lambda s: s.n)
        )  # fmt: skip
        self.step_queue = tuple(q for q in self.step_queue if q != n)
        self.active_run_ids = (*self.active_run_ids, run_id)
        self.updated_at = at
        plan = self.plan
        self._record(
            StepStarted(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                jira_key=self.jira_key,
                n=n,
                step_title=plan.steps[n - 1].title if plan else "",
                run_id=run_id,
                branch=current.branch,
            )
        )
        if self.status in (TaskStatus.BACKLOG, TaskStatus.PLANNING):
            self.move_to(TaskStatus.IN_PROGRESS, at)

    def step_waiting(self, run_id: str, waiting: bool, at: datetime) -> None:
        """The step's current run waits for my approval, or works again."""
        step = self.step_for_run(run_id)
        if step is None or step.run_id != run_id or not step.status.is_active:
            return
        status = StepStatus.WAITING if waiting else StepStatus.RUNNING
        if status is not step.status:
            self._replace_step(replace(step, status=status))
            self.updated_at = at
            self._record(
                StepWaiting(aggregate_id=str(self.id), occurred_at=at, n=step.n, waiting=waiting)
            )

    def step_run_finished(
        self,
        run_id: str,
        at: datetime,
        *,
        status: StepStatus,
        cost_usd: float = 0.0,
        summary: str | None = None,
        reason: str | None = None,
    ) -> int | None:
        """A step's run ended (``done``, ``failed`` or ``cancelled``). Returns the next step
        of a *Start all* chain to start, if any; a step that isn't done stops the chain
        (M3-D24). Idempotent."""
        step = self.step_for_run(run_id)
        if step is None or run_id not in self.active_run_ids:
            return None
        self.active_run_ids = tuple(r for r in self.active_run_ids if r != run_id)
        self.updated_at = at
        if step.run_id != run_id:  # an older run of the step: only its cost counts
            self._replace_step(replace(step, cost_usd=round(step.cost_usd + cost_usd, 4)))
            return None
        self._replace_step(
            step.finished(status, at, cost_usd=cost_usd, summary=summary, reason=reason)
        )
        if status is StepStatus.DONE and summary and summary.strip():
            self._step_summary(step.n, run_id, summary, at)
        self._record(
            StepFinished(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                jira_key=self.jira_key,
                n=step.n,
                status=status,
                run_id=run_id,
                reason=reason,
            )
        )
        if not self.step_queue:
            return None
        if status is not StepStatus.DONE:
            word = "failed" if status is StepStatus.FAILED else "was cancelled"
            self._stop_queue(f"stopped after step {step.n} {word}", at)
            return None
        return self.step_queue[0]

    def queue_steps(self, context_ids: Sequence[str] | None, at: datetime) -> int:
        """*Start all* (M3-D24): the steps not done yet, in order; returns the first to
        start now. The rest start one after another as each one is done."""
        if self.plan is None or not self.plan.approved:
            raise InvariantViolation(
                "approve the plan before starting its steps", code="PLAN_NOT_APPROVED"
            )
        if any(s.status.is_active for s in self.steps):
            raise InvariantViolation(
                "a step is running: wait for it, then start the rest", code="STEP_RUNNING"
            )
        remaining = tuple(
            p.n for p in self.plan.steps if self.step_status(p.n) is not StepStatus.DONE
        )
        if not remaining:
            raise InvariantViolation("every step is done", code="STEPS_DONE")
        self.check_can_start_step(remaining[0])
        self.step_queue = remaining
        self.queue_context_ids = tuple(context_ids) if context_ids is not None else None
        self.updated_at = at
        self._record(StepsQueued(aggregate_id=str(self.id), occurred_at=at, steps=remaining))
        return remaining[0]

    def stop_queue(self, at: datetime, reason: str = "the remaining steps won't start") -> None:
        if self.step_queue:
            self._stop_queue(reason, at)

    def check_follow_up(self, n: int) -> StepRun:
        """The step a follow-up goes to: it must have run (M3-D25)."""
        step = self.step_run(n)
        if step is None or step.run_id is None:
            raise InvariantViolation(
                f"step {n} hasn't run yet: start it first", code="STEP_NOT_STARTED"
            )
        if self.status.is_closed:
            raise InvariantViolation(f"this task is {self.status}", code="TASK_CLOSED")
        return step

    @property
    def total_cost_usd(self) -> float:
        return round(sum(s.cost_usd for s in self.steps), 4)

    def _stop_queue(self, reason: str, at: datetime) -> None:
        self.step_queue, self.queue_context_ids = (), None
        self.updated_at = at
        self._record(
            StepsStopped(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                jira_key=self.jira_key,
                reason=reason,
            )
        )

    # ------------------------------------------------------------------ draft PRs (S3.6)

    def _step_summary(self, n: int, run_id: str, summary: str, at: datetime) -> None:
        """One summary outcome per step (M3-D31): a newer done run replaces its text."""
        text = summary.strip()
        current = next(
            (
                o
                for o in self.outcomes
                if o.step == n
                and o.source is OutcomeSource.AGENT
                and o.outcome.kind is OutcomeKind.SUMMARY
            ),
            None,
        )
        if current is None:
            title = self.plan.steps[n - 1].title if self.plan else ""
            added = self.add_outcome(
                kind=OutcomeKind.SUMMARY,
                title=f"Step {n} · {title}",
                at=at,
                content_md=text,
                source=OutcomeSource.AGENT,
                run_id=run_id,
            )
            self.outcomes = tuple(
                replace(o, step=n) if o.id == added.id else o for o in self.outcomes
            )
            return
        updated = replace(
            current,
            outcome=replace(current.outcome, content_md=text, created_at=at),
            run_id=run_id,
        )
        self.outcomes = tuple(updated if o.id == current.id else o for o in self.outcomes)
        self._record(
            OutcomeChanged(aggregate_id=str(self.id), occurred_at=at, outcome_id=current.id)
        )

    def _done_step(self, n: int) -> StepRun:
        step = self.step_run(n)
        if step is None or step.status is not StepStatus.DONE:
            raise InvariantViolation(
                f"step {n} isn't done: its PR comes once it is", code="STEP_NOT_DONE"
            )
        return step

    def propose_pr(self, n: int, proposal: PullRequestProposal, at: datetime) -> None:
        """A done step's card (M3-D29), or *Open PR* again after *Not now* or a failure.
        When the PR is already open, the card offers to push the new commits to it."""
        step = self._done_step(n)
        if step.pr is not None and step.pr.status is PrStatus.OPENING:
            raise InvariantViolation("its PR is being opened", code="PR_OPENING")
        if step.pr is not None and (step.pr.merged or step.pr.closed):
            raise InvariantViolation(f"step {n}'s PR is already closed", code="PR_CLOSED")
        kept = step.pr if step.pr and step.pr.number else None
        new = replace(
            proposal,
            status=PrStatus.PROPOSED,
            number=kept.number if kept else None,
            url=kept.url if kept else None,
            opened_at=kept.opened_at if kept else None,
            error=None,
        )
        self._replace_step(replace(step, pr=new))
        self.updated_at = at
        self._record(
            PullRequestProposed(
                aggregate_id=str(self.id), occurred_at=at, n=n, head=new.head, base=new.base
            )
        )

    def dismiss_pr(self, n: int, at: datetime) -> None:
        step = self._done_step(n)
        if step.pr is None or step.pr.status is not PrStatus.PROPOSED:
            return
        self._pr_status(step, replace(step.pr, status=PrStatus.DISMISSED), at)

    def pr_opening(self, n: int, title: str, body: str, at: datetime) -> PullRequestProposal:
        """I approved this one PR (M3-D28): the app pushes and opens it now."""
        step = self._done_step(n)
        pr = step.pr
        if pr is None or pr.status not in (PrStatus.PROPOSED, PrStatus.FAILED):
            raise InvariantViolation(
                f"step {n} has no PR waiting to be opened", code="PR_NOT_PROPOSED"
            )
        if any(r in self.active_run_ids for r in step.run_ids):
            raise InvariantViolation(f"step {n} is running", code="STEP_RUNNING")
        if pr.number is None and step.start_point:
            before = next((s for s in self.steps if s.branch == step.start_point), None)
            if before is not None and (before.pr is None or before.pr.number is None):
                raise InvariantViolation(
                    f"open step {before.n}'s PR first: this one targets its branch",
                    code="BASE_NOT_PUSHED",
                )
        opening = replace(
            pr, status=PrStatus.OPENING, title=title.strip(), body=body.strip(), error=None
        )
        self._pr_status(step, opening, at)
        return opening

    def pr_failed(self, n: int, error: str, at: datetime) -> None:
        step = self.step_run(n)
        if step is None or step.pr is None:
            return
        failed = replace(step.pr, status=PrStatus.FAILED, error=error.strip()[:500] or "failed")
        self._pr_status(step, failed, at)

    def pr_opened(self, n: int, number: int, url: str, at: datetime) -> None:
        """The draft PR is open: an outcome (M3-D31) and, on the first PR, In review."""
        step = self.step_run(n)
        if step is None or step.pr is None:
            raise NotFound(f"step {n} has no PR")
        first = step.pr.opened_at is None
        opened = replace(
            step.pr,
            status=PrStatus.OPEN,
            number=number,
            url=url,
            error=None,
            opened_at=step.pr.opened_at or at,
            rewritten=False,
        )
        self._replace_step(replace(step, pr=opened))
        self.updated_at = at
        if not any(o.outcome.ref and o.outcome.ref.url == url for o in self.outcomes):
            added = self.add_outcome(
                kind=OutcomeKind.PULL_REQUEST,
                title=f"#{number} {opened.title}",
                url=url,
                at=at,
                source=OutcomeSource.AGENT,
                run_id=step.run_id,
            )
            self.outcomes = tuple(
                replace(o, step=n) if o.id == added.id else o for o in self.outcomes
            )
        if first:
            self._record(
                PullRequestOpened(
                    aggregate_id=str(self.id),
                    occurred_at=at,
                    title=self.title,
                    jira_key=self.jira_key,
                    n=n,
                    number=number,
                    url=url,
                    base=opened.base,
                )
            )
        else:
            self._record(
                PullRequestChanged(
                    aggregate_id=str(self.id), occurred_at=at, n=n, status=PrStatus.OPEN
                )
            )
        if self.status in (TaskStatus.BACKLOG, TaskStatus.PLANNING, TaskStatus.IN_PROGRESS):
            self.move_to(TaskStatus.IN_REVIEW, at)

    # ------------------------------------------------------------------ PR sync (S3.7)

    @property
    def open_prs(self) -> tuple[StepRun, ...]:
        """Steps whose PR is on GitHub and not merged or closed yet: what a sync reads."""
        return tuple(
            s
            for s in self.steps
            if s.pr is not None and s.pr.number is not None and not (s.pr.merged or s.pr.closed)
        )

    def pr_synced(self, n: int, sync: PrSync) -> None:
        step = self.step_run(n)
        if step is None or step.pr is None or step.pr.number is None:
            return
        pr, before, number = step.pr, step.pr.sync, step.pr.number
        if before is not None and replace(before, synced_at=sync.synced_at) == sync:
            self._replace_step(replace(step, pr=replace(pr, sync=sync)))
            return
        if sync.merged_at is None and sync.state is PrState.MERGED:
            sync = replace(sync, merged_at=before.merged_at if before else sync.synced_at)
        self._replace_step(replace(step, pr=replace(pr, sync=sync, base=sync.base)))
        self.updated_at = sync.synced_at
        if before is None or before.state is not sync.state:
            self.done_hint_dismissed = False
        new_state = before is None or before.state is not sync.state
        if sync.state is PrState.MERGED and new_state:
            self._record(
                PullRequestMerged(
                    aggregate_id=str(self.id),
                    occurred_at=sync.synced_at,
                    title=self.title,
                    jira_key=self.jira_key,
                    n=n,
                    number=number,
                )
            )
        elif sync.ci is CiState.FAILING and (before is None or before.ci is not CiState.FAILING):
            self._record(
                CiFailing(
                    aggregate_id=str(self.id),
                    occurred_at=sync.synced_at,
                    title=self.title,
                    jira_key=self.jira_key,
                    n=n,
                    number=number,
                )
            )
        else:
            self._record(
                PullRequestChanged(
                    aggregate_id=str(self.id), occurred_at=sync.synced_at, n=n, status=pr.status
                )
            )

    def prs_sync_finished(self, at: datetime, error: str | None = None) -> None:
        self.prs_synced_at = at
        self.prs_sync_error = (error or "").strip()[:300] or None
        self._record(
            PullRequestsSynced(aggregate_id=str(self.id), occurred_at=at, error=self.prs_sync_error)
        )

    def needs_retarget(self, n: int) -> bool:
        """Step ``n``'s open PR still targets an earlier step's branch whose PR is merged
        (GitHub didn't retarget it): the card "Retarget #124 to main?" (M3-D32)."""
        step = self.step_run(n)
        if step is None or step.pr is None or step.pr.number is None:
            return False
        if step.pr.merged or step.pr.closed:
            return False
        earlier = next((s for s in self.steps if s.branch == step.pr.base), None)
        return earlier is not None and earlier.pr is not None and earlier.pr.merged

    def can_rebase(self, n: int) -> bool:
        """Step ``n`` was stacked on a step whose PR is merged and its own PR now targets the
        base branch: *Rebase onto main* (M3-D33) drops the earlier step's squashed commits."""
        step = self.step_run(n)
        if step is None or step.start_point is None or step.pr is None:
            return False
        if step.pr.number is None or step.pr.merged or step.pr.closed:
            return False
        earlier = next((s for s in self.steps if s.branch == step.start_point), None)
        merged = earlier is not None and earlier.pr is not None and earlier.pr.merged
        return merged and step.pr.base != step.start_point

    def pr_retargeted(self, n: int, base: str, at: datetime) -> None:
        step = self.step_run(n)
        if step is None or step.pr is None:
            raise NotFound(f"step {n} has no PR")
        sync = replace(step.pr.sync, base=base) if step.pr.sync else None
        self._pr_status(step, replace(step.pr, base=base, sync=sync), at)

    @property
    def done_suggested(self) -> bool:
        """ "All PRs merged — mark done?" (M3-D5, D35): every PR merged or closed, at least
        one merged; never moves the task by itself."""
        if self.status not in (TaskStatus.IN_PROGRESS, TaskStatus.IN_REVIEW):
            return False
        prs = [s.pr for s in self.steps if s.pr is not None and s.pr.number is not None]
        if not prs or self.done_hint_dismissed:
            return False
        return all(p.merged or p.closed for p in prs) and any(p.merged for p in prs)

    def dismiss_done_hint(self, at: datetime) -> None:
        if not self.done_suggested:
            return
        self.done_hint_dismissed = True
        self.updated_at = at
        self._record(
            PullRequestChanged(aggregate_id=str(self.id), occurred_at=at, n=0, status=PrStatus.OPEN)
        )

    def cleanup_targets(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """``(run ids, branches)``: every step run (whichever still holds its worktree) and
        the local ``wa/…`` branches whose PR is merged (M3-D34). Unmerged branches stay."""
        runs = tuple(r for s in self.steps for r in s.run_ids)
        branches = tuple(
            s.branch for s in self.steps if s.pr is not None and s.pr.merged and s.branch
        )
        return runs, branches

    def cleaned_up(self, worktrees: int, branches: Sequence[str], at: datetime) -> None:
        self.cleaned_up_at = at
        self.updated_at = at
        self._record(
            TaskCleanedUp(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                jira_key=self.jira_key,
                worktrees=worktrees,
                branches=tuple(branches),
            )
        )

    def _pr_status(self, step: StepRun, pr: PullRequestProposal, at: datetime) -> None:
        self._replace_step(replace(step, pr=pr))
        self.updated_at = at
        self._record(
            PullRequestChanged(
                aggregate_id=str(self.id), occurred_at=at, n=step.n, status=pr.status
            )
        )

    def _replace_step(self, step: StepRun) -> None:
        self.steps = tuple(step if s.n == step.n else s for s in self.steps)

    # ------------------------------------------------------------------ context (S3.4b)

    def check_context_room(self) -> None:
        if len(self.context) >= MAX_CONTEXT_DOCS:
            raise InvariantViolation(
                f"a task has at most {MAX_CONTEXT_DOCS} context documents", code="CONTEXT_FULL"
            )

    def add_context(self, doc: ContextDoc, at: datetime) -> None:
        """At most 20 documents; a link once (M3-D20)."""
        self.check_context_room()
        if doc.url and any(d.url == doc.url for d in self.context):
            raise InvariantViolation(
                f"{doc.url} is already in this task's context", code="CONTEXT_EXISTS"
            )
        self.context = (*self.context, doc)
        self.updated_at = at
        self._record(
            ContextAdded(
                aggregate_id=str(self.id),
                occurred_at=at,
                doc_id=doc.id,
                kind=doc.kind,
                title=doc.title,
            )
        )

    def remove_context(self, doc_id: str, at: datetime) -> ContextDoc:
        doc = self.context_doc(doc_id)
        self.context = tuple(d for d in self.context if d.id != doc_id)
        self.updated_at = at
        self._record(ContextRemoved(aggregate_id=str(self.id), occurred_at=at, doc_id=doc_id))
        return doc

    def context_doc(self, doc_id: str) -> ContextDoc:
        for doc in self.context:
            if doc.id == doc_id:
                return doc
        raise NotFound(f"context document {doc_id} not found on this task")

    def context_read(self, doc_id: str, read: LastRead) -> None:
        """A link was read again (when a run starts): what the agent got."""
        self.context = tuple(
            replace(d, last_read=read) if d.id == doc_id else d for d in self.context
        )

    # ------------------------------------------------------------------ outcomes

    def add_outcome(
        self,
        *,
        kind: OutcomeKind,
        title: str,
        at: datetime,
        url: str | None = None,
        content_md: str | None = None,
        source: OutcomeSource = OutcomeSource.ME,
        run_id: str | None = None,
    ) -> TaskOutcome:
        url = _url(url)
        if url is not None and any(
            o.outcome.ref and o.outcome.ref.url == url for o in self.outcomes
        ):
            raise InvariantViolation(
                f"{url} is already an outcome of this task", code="OUTCOME_EXISTS"
            )
        if len(self.outcomes) >= MAX_OUTCOMES:
            raise InvariantViolation(f"a task has at most {MAX_OUTCOMES} outcomes")
        if url is None and not (content_md or "").strip():
            raise InvalidValue("an outcome needs a link or some text")
        clean = " ".join(title.split()) or (url or "")
        ref = ExternalRef(_system(url), url, url) if url else None
        added = TaskOutcome(
            id=str(uuid.uuid4()),
            outcome=Outcome(kind, clean[:MAX_TITLE], at, ref, (content_md or "").strip() or None),
            source=source,
            run_id=run_id,
        )
        self.outcomes = (*self.outcomes, added)
        self.updated_at = at
        self._record(
            OutcomeAdded(
                aggregate_id=str(self.id),
                occurred_at=at,
                task_title=self.title,
                outcome_id=added.id,
                kind=kind,
                title=added.outcome.title,
                url=url,
            )
        )
        return added

    def remove_outcome(self, outcome_id: str, at: datetime) -> None:
        if not any(o.id == outcome_id for o in self.outcomes):
            raise NotFound(f"outcome {outcome_id} not found on this task")
        self.outcomes = tuple(o for o in self.outcomes if o.id != outcome_id)
        self.updated_at = at
        self._record(
            OutcomeRemoved(aggregate_id=str(self.id), occurred_at=at, outcome_id=outcome_id)
        )


__all__ = [
    "EVENT_TYPES",
    "CiFailing",
    "ContextAdded",
    "ContextRemoved",
    "CriterionTicked",
    "JiraSnapshot",
    "OutcomeAdded",
    "OutcomeChanged",
    "OutcomeRemoved",
    "OutcomeSource",
    "PlanApproved",
    "PlanEdited",
    "PlanProposed",
    "PlanningFailed",
    "PlanningStarted",
    "PullRequestChanged",
    "PullRequestMerged",
    "PullRequestOpened",
    "PullRequestProposed",
    "PullRequestsSynced",
    "StepFinished",
    "StepStarted",
    "StepWaiting",
    "StepsQueued",
    "StepsStopped",
    "Task",
    "TaskCleanedUp",
    "TaskCreated",
    "TaskEdited",
    "TaskId",
    "TaskOutcome",
    "TaskReposChanged",
    "TaskStatus",
    "TaskStatusChanged",
    "clean_title",
]
