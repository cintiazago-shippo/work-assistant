"""Task aggregate (F3, 03 Domain): a piece of engineering work, usually a Jira ticket,
taken from idea to merged PR with agents. Pure Python: no frameworks, no I/O.

S3.1 holds the task, its Jira snapshot, status, outcomes and notes; S3.2 its repositories;
S3.4 the plan the planner proposes and I edit and approve. Agent runs per step: S3.5.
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
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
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

    @classmethod
    def create(
        cls,
        *,
        title: str,
        at: datetime,
        description_md: str | None = None,
        jira: JiraSnapshot | None = None,
    ) -> "Task":
        task = cls(
            TaskId.new(),
            title=clean_title(title),
            status=TaskStatus.BACKLOG,
            created_at=at,
            updated_at=at,
            description_md=_clean_text(description_md, MAX_DESCRIPTION, "description"),
            jira=jira,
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
        """Once a step has started (S3.5) the plan is fixed. Nothing starts steps yet."""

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
    "ContextAdded",
    "ContextRemoved",
    "JiraSnapshot",
    "OutcomeAdded",
    "OutcomeRemoved",
    "OutcomeSource",
    "PlanApproved",
    "PlanEdited",
    "PlanProposed",
    "PlanningFailed",
    "PlanningStarted",
    "Task",
    "TaskCreated",
    "TaskEdited",
    "TaskId",
    "TaskOutcome",
    "TaskReposChanged",
    "TaskStatus",
    "TaskStatusChanged",
    "clean_title",
]
