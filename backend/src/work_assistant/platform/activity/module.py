"""Activity log (platform context): an append-only record of what the user did, fed by
every ``ActivityEvent`` (specs/03-domain-model.md §3). Source of truth for goals and the
daily review (F6)."""

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.platform.activity.api import ACTIVITY_QUERIES
from work_assistant.platform.activity.container import ActivityContainer
from work_assistant.platform.activity.domain.entry import ActivityRecorded
from work_assistant.platform.activity.infrastructure.tables import metadata
from work_assistant.platform.activity.interface.mcp import activity_tools
from work_assistant.platform.activity.interface.router import build_router
from work_assistant.shared_kernel.application.facades import FacadeKey
from work_assistant.shared_kernel.application.mcp_tools import McpTool
from work_assistant.shared_kernel.domain.activity import ActivityEvent
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, Module


class ActivityModule(Module[ActivityContainer]):
    name = "activity"
    schema = "activity"

    def create_container(self, core: CoreContainer) -> ActivityContainer:
        return ActivityContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: ActivityContainer) -> Sequence[APIRouter]:
        return [build_router(list_activity=container.list_activity())]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [ActivityRecorded]

    def event_handlers(self, container: ActivityContainer) -> Sequence[EventSubscription[Any]]:
        # The base class: every module's ActivityEvent subclasses reach this handler.
        return [EventSubscription(ActivityEvent, container.record_activity())]

    def facades(self, container: ActivityContainer) -> Mapping[FacadeKey[Any], object]:
        return {ACTIVITY_QUERIES: container.queries()}

    def mcp_tools(self, container: ActivityContainer) -> Sequence[McpTool]:
        return activity_tools(log=container.log_activity())


MODULE = ActivityModule()
