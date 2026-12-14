"""Performance module (F6): goals for the day, week and month. The daily review and
day-coach arrive in M4."""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.performance.container import PerformanceContainer
from work_assistant.modules.performance.domain.goal import EVENT_TYPES
from work_assistant.modules.performance.infrastructure.tables import metadata
from work_assistant.modules.performance.interface.mcp import goal_tools
from work_assistant.modules.performance.interface.router import build_router
from work_assistant.platform.activity.api import ActivityRecorded
from work_assistant.shared_kernel.application.mcp_tools import McpTool
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, Module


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
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return EVENT_TYPES

    def event_handlers(self, container: PerformanceContainer) -> Sequence[EventSubscription[Any]]:
        count_todos = container.count_todos()

        async def on_activity(event: ActivityRecorded) -> None:
            await count_todos(event.kind, event.happened_at)

        return [EventSubscription(ActivityRecorded, on_activity)]

    def mcp_tools(self, container: PerformanceContainer) -> Sequence[McpTool]:
        return goal_tools(list_goals=container.list_goals())


MODULE = PerformanceModule()
