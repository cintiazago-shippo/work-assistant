"""Tasks use cases with in-memory fakes (TSK-FR-01, 07)."""

from collections.abc import Collection
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import pytest

from work_assistant.modules.tasks.application.ports import JiraTicket, TaskRepository
from work_assistant.modules.tasks.application.use_cases import (
    AddOutcome,
    AddOutcomeHandler,
    ChangeStatus,
    ChangeStatusHandler,
    CreateTask,
    CreateTaskHandler,
    EditTask,
    EditTaskHandler,
    GetTaskHandler,
    ListTasksHandler,
    RemoveOutcomeHandler,
)
from work_assistant.modules.tasks.domain.task import Task, TaskId, TaskStatus
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvalidValue,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.values import OutcomeKind
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
TICKET = JiraTicket(
    key="CET-88",
    url="https://shippo.atlassian.net/browse/CET-88",
    summary="partner instrumentation for `/manifests` requests",
    description_md="AC:\n\n* Add new manifests tab to dashboard",
    status="To Do",
    issue_type="Task",
    priority="Medium",
    project="CET",
    parent_key="CET-1",
    labels=("whatnot",),
    components=("manifests",),
)


class FakeJira:
    def __init__(self) -> None:
        self.reads: list[str] = []

    async def ticket(self, key: str) -> JiraTicket:
        self.reads.append(key)
        if key.strip().upper() != "CET-88":
            raise NotFound(f"Jira has no issue {key}")
        return TICKET


class FakeRepository:
    def __init__(self, uow: "FakeUow") -> None:
        self._uow = uow

    async def add(self, task: Task) -> None:
        task.version = 1
        self._uow.store[task.id] = task
        self._uow.track(task)

    async def get(self, task_id: TaskId) -> Task:
        try:
            task = self._uow.store[task_id]
        except KeyError:
            raise NotFound(str(task_id)) from None
        self._uow.track(task)
        return task

    async def save(self, task: Task, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != task.version:
            raise ConcurrencyConflict("stale")
        if task.pending_events:
            task.version += 1

    async def list(self, statuses: Collection[TaskStatus] | None = None) -> list[Task]:
        items = [t for t in self._uow.store.values() if not statuses or t.status in statuses]
        return sorted(items, key=lambda t: t.updated_at, reverse=True)

    async def open_for_jira(self, key: str) -> Task | None:
        return next(
            (
                t
                for t in self._uow.store.values()
                if t.jira and t.jira.key == key and not t.status.is_closed
            ),
            None,
        )


class FakeUow:
    def __init__(self) -> None:
        self.store: dict[TaskId, Task] = {}
        self.committed_events: list[DomainEvent] = []
        self._tracked: list[AggregateRoot[Any]] = []

    async def __aenter__(self) -> Self:
        self._tracked = []
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._tracked = []

    @property
    def tasks(self) -> TaskRepository:
        return FakeRepository(self)

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self.committed_events.append(event)

    async def commit(self) -> None:
        for aggregate in self._tracked:
            self.committed_events.extend(aggregate.pull_events())

    async def rollback(self) -> None:
        pass


class World:
    def __init__(self) -> None:
        self.uow = FakeUow()
        self.jira = FakeJira()
        clock = FixedClock(NOW)
        deps = (lambda: self.uow, clock)
        self.create = CreateTaskHandler(*deps, jira=self.jira)
        self.get = GetTaskHandler(*deps)
        self.list = ListTasksHandler(*deps)
        self.edit = EditTaskHandler(*deps)
        self.status = ChangeStatusHandler(*deps)
        self.add_outcome = AddOutcomeHandler(*deps)
        self.remove_outcome = RemoveOutcomeHandler(*deps)


@pytest.fixture
def world() -> World:
    return World()


async def test_tsk_fr_01_create_from_a_jira_key_imports_the_ticket(world: World) -> None:
    created = await world.create(CreateTask(jira_key=" cet-88 "))

    assert created.title == TICKET.summary
    assert created.description_md == TICKET.description_md
    assert created.status is TaskStatus.BACKLOG
    assert created.jira is not None
    assert (created.jira.key, created.jira.project, created.jira.components) == (
        "CET-88",
        "CET",
        ("manifests",),
    )
    assert [e.event_type for e in world.uow.committed_events] == ["Tasks.TaskCreated"]


async def test_tsk_fr_01_my_title_and_description_win_over_the_ticket(world: World) -> None:
    created = await world.create(
        CreateTask(jira_key="CET-88", title="Manifests tab", description_md="")
    )
    assert (created.title, created.description_md) == ("Manifests tab", "")


async def test_tsk_fr_01_create_by_hand_or_refuse_nothing(world: World) -> None:
    created = await world.create(CreateTask(title="Spike: caching"))
    assert created.jira is None
    assert world.jira.reads == []
    with pytest.raises(InvalidValue, match="Jira key or a title"):
        await world.create(CreateTask())


async def test_one_open_task_per_ticket(world: World) -> None:
    first = await world.create(CreateTask(jira_key="CET-88"))
    with pytest.raises(InvariantViolation, match="CET-88 already has a task") as error:
        await world.create(CreateTask(jira_key="CET-88"))
    assert error.value.code == "TASK_EXISTS"

    await world.status(ChangeStatus(first.id, TaskStatus.CANCELLED))
    again = await world.create(CreateTask(jira_key="CET-88"))  # a closed one doesn't count
    assert again.id != first.id


async def test_unknown_tickets_are_not_found(world: World) -> None:
    with pytest.raises(NotFound):
        await world.create(CreateTask(jira_key="CET-1"))
    assert world.uow.store == {}


async def test_edit_status_and_outcomes_with_versions(world: World) -> None:
    created = await world.create(CreateTask(title="Spike"))
    edited = await world.edit(EditTask(created.id, notes_md="ask Ana", expected_version=1))
    assert (edited.notes_md, edited.version) == ("ask Ana", 2)
    with pytest.raises(ConcurrencyConflict):
        await world.edit(EditTask(created.id, title="x", expected_version=1))

    moved = await world.status(ChangeStatus(created.id, TaskStatus.IN_PROGRESS))
    assert moved.status is TaskStatus.IN_PROGRESS
    assert [t.id for t in await world.list([TaskStatus.IN_PROGRESS])] == [created.id]
    assert await world.list([TaskStatus.DONE]) == []

    with_pr = await world.add_outcome(
        AddOutcome(
            created.id, OutcomeKind.PULL_REQUEST, url="https://github.com/goshippo/api/pull/1"
        )
    )
    [outcome] = with_pr.outcomes
    assert outcome.url == "https://github.com/goshippo/api/pull/1"
    without = await world.remove_outcome(created.id, outcome.id)
    assert without.outcomes == ()
    assert (await world.get(created.id)).version == without.version
