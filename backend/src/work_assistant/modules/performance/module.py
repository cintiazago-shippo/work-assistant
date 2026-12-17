"""Performance module (F6): goals for the day, week and month, and the daily review (M4)."""

from collections.abc import Sequence
from typing import Any

import structlog
from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.performance.container import PerformanceContainer
from work_assistant.modules.performance.domain.day import EVENT_TYPES as DAY_EVENT_TYPES
from work_assistant.modules.performance.domain.goal import EVENT_TYPES
from work_assistant.modules.performance.domain.reminder import EVENT_TYPES as REMINDER_EVENT_TYPES
from work_assistant.modules.performance.infrastructure.tables import metadata
from work_assistant.modules.performance.interface.days_router import build_days_router
from work_assistant.modules.performance.interface.mcp import goal_tools
from work_assistant.modules.performance.interface.router import build_router
from work_assistant.modules.performance.interface.start_router import build_start_router
from work_assistant.platform.activity.api import ActivityRecorded
from work_assistant.platform.agents.api import RunFinished
from work_assistant.shared_kernel.application.mcp_tools import McpTool
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, JobDefinition, Module

log = structlog.get_logger(__name__)


class PerformanceModule(Module[PerformanceContainer]):
    name = "performance"
    schema = "performance"

    def create_container(self, core: CoreContainer) -> PerformanceContainer:
        return PerformanceContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: PerformanceContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                create=container.create_goal(),
                edit=container.edit_goal(),
                update_progress=container.update_progress(),
                archive=container.archive_goal(),
                restore=container.restore_goal(),
                list_goals=container.list_goals(),
                get=container.get_goal(),
            ),
            build_days_router(
                get_day=container.get_day(),
                edit_day=container.edit_day(),
                choose_todo=container.choose_todo(),
                close_day=container.close_day(),
                reopen_day=container.reopen_day(),
                list_days=container.list_days(),
                run_coach=container.run_coach(),
                accept_suggestion=container.accept_suggestion(),
                dismiss_suggestion=container.dismiss_suggestion(),
            ),
            build_start_router(
                get_start=container.get_start(),
                start_day=container.start_day(),
                skip_start=container.skip_start(),
                skip_day=container.skip_day(),
                get_reminder=container.get_reminder(),
                set_reminder=container.set_reminder(),
                reminder_shown=container.reminder_shown(),
            ),
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return (*EVENT_TYPES, *DAY_EVENT_TYPES, *REMINDER_EVENT_TYPES)

    def event_handlers(self, container: PerformanceContainer) -> Sequence[EventSubscription[Any]]:
        count_todos = container.count_todos()

        coach_finished = container.coach_finished()

        async def on_activity(event: ActivityRecorded) -> None:
            await count_todos(event.kind, event.happened_at)

        async def on_run_finished(event: RunFinished) -> None:
            owner = event.owner
            if owner is None or owner.module != "performance" or owner.type != "day":
                return
            await coach_finished(owner.id, event.aggregate_id)  # S4.3

        return [
            EventSubscription(ActivityRecorded, on_activity),
            EventSubscription(RunFinished, on_run_finished),
        ]

    def jobs(self, container: PerformanceContainer) -> Sequence[JobDefinition]:
        # At the day boundary (WA_DAY_STARTS_AT, user's timezone): today's record and its
        # planned snapshot (M4-D6, D7).
        start = container.day_config().starts_at
        cron = f"{start.minute} {start.hour} * * *"
        return [JobDefinition("performance.open_day", container.open_day(), cron=cron)]

    async def on_startup(self, container: PerformanceContainer) -> None:
        try:  # the first request opens the day too, so a failure here isn't fatal
            await container.open_day()()
        except Exception:
            log.warning("performance.open_day_failed", exc_info=True)

    def mcp_tools(self, container: PerformanceContainer) -> Sequence[McpTool]:
        return goal_tools(list_goals=container.list_goals())


MODULE = PerformanceModule()
