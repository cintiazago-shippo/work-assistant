"""Tasks module (F3): Jira ticket → plan → agent runs → draft PRs (M3). Everything it plugs
into the app (specs/01-architecture.md §4)."""

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.tasks.api import FIX_TASKS, LOCAL_REPOS, TASKS_DONE
from work_assistant.modules.tasks.container import TasksContainer
from work_assistant.modules.tasks.domain.task import EVENT_TYPES
from work_assistant.modules.tasks.infrastructure.tables import metadata
from work_assistant.modules.tasks.interface.router import build_router
from work_assistant.platform.agents.api import RunFinished, RunStatus, RunStatusChanged
from work_assistant.shared_kernel.application.facades import FacadeKey
from work_assistant.shared_kernel.application.jobs import JobDefinition
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, Module


class TasksModule(Module[TasksContainer]):
    name = "tasks"
    schema = "tasks"

    def create_container(self, core: CoreContainer) -> TasksContainer:
        return TasksContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: TasksContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                create=container.create_task(),
                get=container.get_task(),
                list_tasks=container.list_tasks(),
                edit=container.edit_task(),
                change_status=container.change_status(),
                add_outcome=container.add_outcome(),
                remove_outcome=container.remove_outcome(),
                list_repos=container.list_repos(),
                set_repos=container.set_repos(),
                plan=container.plan_task(),
                edit_plan=container.edit_plan(),
                approve_plan=container.approve_plan(),
                add_context_link=container.add_context_link(),
                add_context_file=container.add_context_file(),
                remove_context=container.remove_context(),
                read_context_again=container.read_context_again(),
                preview_context=container.preview_context(),
                steps=container.steps(),
                sync=container.pr_sync(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return EVENT_TYPES

    def facades(self, container: TasksContainer) -> Mapping[FacadeKey[Any], object]:
        return {
            TASKS_DONE: container.tasks_done(),
            LOCAL_REPOS: container.local_repos(),
            FIX_TASKS: container.fix_tasks(),
        }

    def jobs(self, container: TasksContainer) -> Sequence[JobDefinition]:
        # Every 5 min: the PRs of tasks in review (CI, reviews, merged; S3.7, M3-D4).
        return [JobDefinition("tasks.sync_prs", container.pr_sync().sync_all, cron="*/5 * * * *")]

    def event_handlers(self, container: TasksContainer) -> Sequence[EventSubscription[Any]]:
        handler = container.run_finished()
        steps = container.steps()

        async def on_run_finished(event: RunFinished) -> None:
            owner = event.owner
            if owner is None or owner.module != "tasks" or owner.type != "task":
                return
            # A step's run (S3.5), else the planner's.
            if not await steps.run_finished(owner.id, event.aggregate_id):
                await handler(owner.id, event.aggregate_id)

        async def on_run_status(event: RunStatusChanged) -> None:
            owner = event.owner
            if owner is None or owner.module != "tasks" or owner.type != "task":
                return
            if event.status in (RunStatus.WAITING_APPROVAL, RunStatus.RUNNING):
                waiting = event.status is RunStatus.WAITING_APPROVAL
                await steps.run_status_changed(owner.id, event.aggregate_id, waiting=waiting)

        return [
            EventSubscription(RunFinished, on_run_finished),
            EventSubscription(RunStatusChanged, on_run_status),
        ]


MODULE = TasksModule()
