"""Incidents module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.incidents.application.use_cases import COLLECT_JOB
from work_assistant.modules.incidents.container import IncidentsContainer
from work_assistant.modules.incidents.domain.investigation import (
    InvestigationChanged,
    InvestigationOpened,
    InvestigationResolved,
)
from work_assistant.modules.incidents.domain.signals import SignalAdded, SignalChanged
from work_assistant.modules.incidents.infrastructure.tables import metadata
from work_assistant.modules.incidents.interface.router import build_router
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import JobDefinition, Module


class IncidentsModule(Module[IncidentsContainer]):
    name = "incidents"
    schema = "incidents"

    def create_container(self, core: CoreContainer) -> IncidentsContainer:
        return IncidentsContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: IncidentsContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                investigations=container.investigations(),
                signals=container.signals(),
                jobs=container.core.job_queue(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [
            InvestigationOpened,
            InvestigationChanged,
            InvestigationResolved,
            SignalAdded,
            SignalChanged,
        ]

    def jobs(self, container: IncidentsContainer) -> Sequence[JobDefinition]:
        # Collection records failures per source; a crashed job is retried once.
        return [JobDefinition(COLLECT_JOB, container.collect_job(), retries=1)]


MODULE = IncidentsModule()
