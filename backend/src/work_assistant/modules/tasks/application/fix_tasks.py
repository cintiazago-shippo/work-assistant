"""``FIX_TASKS``: an investigation's fix becomes a Task (S6.4, INC-FR-07). Backlog, nothing
runs by itself; ``origin`` links back to the investigation. When the investigation's Jira key
already has an open task, that task is the fix (your answer Q1): the note goes on its notes."""

from collections.abc import Callable
from dataclasses import dataclass

from work_assistant.modules.tasks.application.ports import TasksUnitOfWork
from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.modules.tasks.domain.task import JiraSnapshot, Task, TaskId
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound
from work_assistant.shared_kernel.domain.values import WorkItemRef


@dataclass(frozen=True)
class FixTaskRequest:
    title: str
    description_md: str
    origin: WorkItemRef
    #: Added to an existing task's notes when the Jira key already has one.
    note: str
    jira_key: str | None = None
    jira_url: str | None = None
    repo_path: str | None = None
    repo_name: str | None = None
    repo_base_branch: str | None = None


@dataclass(frozen=True)
class FixTask:
    task_id: str
    title: str
    status: str
    #: True when an existing task (same Jira key) was linked instead of a new one.
    existing: bool


class FixTasksHandler:
    def __init__(self, uow: Callable[[], TasksUnitOfWork], clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def create(self, request: FixTaskRequest) -> FixTask:
        now = self._clock.now()
        async with self._uow() as uow:
            if request.jira_key and (existing := await uow.tasks.open_for_jira(request.jira_key)):
                existing.link_origin(request.origin, note=request.note, at=now)
                await uow.tasks.save(existing)
                await uow.commit()
                return FixTask(str(existing.id), existing.title, existing.status.value, True)
            jira = (
                JiraSnapshot(key=request.jira_key, url=request.jira_url or "")
                if request.jira_key
                else None
            )
            task = Task.create(
                title=request.title[:200],
                description_md=request.description_md,
                jira=jira,
                origin=request.origin,
                at=now,
            )
            if request.repo_path and request.repo_name:
                try:
                    repo = TaskRepo(
                        request.repo_path, request.repo_name, request.repo_base_branch or "main"
                    )
                except InvalidValue:
                    repo = None
                if repo is not None:
                    task.set_repos([repo], now)
            await uow.tasks.add(task)
            await uow.commit()
        return FixTask(str(task.id), task.title, task.status.value, False)

    async def status(self, task_id: str) -> FixTask | None:
        async with self._uow() as uow:
            try:
                task = await uow.tasks.get(TaskId.parse(task_id))
            except (NotFound, InvalidValue):
                return None
        return FixTask(str(task.id), task.title, task.status.value, False)

    async def add_note(self, task_id: str, note: str) -> None:
        async with self._uow() as uow:
            try:
                task = await uow.tasks.get(TaskId.parse(task_id))
            except (NotFound, InvalidValue):
                return
            task.add_note(note, at=self._clock.now())
            await uow.tasks.save(task)
            await uow.commit()
