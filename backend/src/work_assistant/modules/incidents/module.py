"""Incidents module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.incidents.application.use_cases import COLLECT_JOB
from work_assistant.modules.incidents.container import IncidentsContainer
from work_assistant.modules.incidents.domain.hypotheses import HypothesisAdded, HypothesisChanged
from work_assistant.modules.incidents.domain.investigation import (
    InvestigationChanged,
    InvestigationOpened,
    InvestigationResolved,
    InvestigationStatusChanged,
    RootCauseMarked,
)
from work_assistant.modules.incidents.domain.runs import (
    FailingTestWritten,
    InvestigationRunFinished,
    InvestigationRunStarted,
)
from work_assistant.modules.incidents.domain.signals import SignalAdded, SignalChanged
from work_assistant.modules.incidents.domain.timeline import TimelineChanged
from work_assistant.modules.incidents.infrastructure.tables import metadata
from work_assistant.modules.incidents.interface.router import build_router
from work_assistant.platform.activity.api import ActivityRecorded
from work_assistant.platform.agents.api import RunFinished, RunStatus, RunStatusChanged
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.values import WorkItemRef
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, JobDefinition, Module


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
                hypotheses=container.hypotheses(),
                timeline=container.timeline(),
                investigate=container.investigate(),
                fix_task=container.fix_task(),
                reproduce=container.reproduce(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [
            InvestigationOpened,
            InvestigationChanged,
            InvestigationResolved,
            SignalAdded,
            SignalChanged,
            InvestigationStatusChanged,
            RootCauseMarked,
            HypothesisAdded,
            HypothesisChanged,
            TimelineChanged,
            InvestigationRunStarted,
            InvestigationRunFinished,
            FailingTestWritten,
        ]

    def event_handlers(self, container: IncidentsContainer) -> Sequence[EventSubscription[Any]]:
        investigate = container.investigate()
        timeline = container.timeline()
        fix_task = container.fix_task()
        reproduce = container.reproduce()

        def ours(owner: WorkItemRef | None) -> bool:
            return owner is not None and owner.module == "incidents"

        async def on_run_finished(event: RunFinished) -> None:
            if ours(event.owner):
                await investigate.finished(event.aggregate_id)
                await reproduce.finished(event.aggregate_id)

        async def on_run_status(event: RunStatusChanged) -> None:
            # Paused by the daily agent budget: the run ends with that reason (S6.3)
            if event.status is RunStatus.PAUSED and ours(event.owner):
                await investigate.finished(event.aggregate_id)
                await reproduce.finished(event.aggregate_id)

        async def on_status(event: InvestigationStatusChanged) -> None:
            await timeline.status_changed(event.aggregate_id, event.previous, event.status)

        async def on_activity(event: ActivityRecorded) -> None:
            # The fix task moved: keep the "done — resolve?" hint current (S6.4)
            if event.kind == "tasks.status_changed" and event.item.module == "tasks":
                await fix_task.task_changed(event.item.id)

        return [
            EventSubscription(RunFinished, on_run_finished),
            EventSubscription(ActivityRecorded, on_activity),
            EventSubscription(RunStatusChanged, on_run_status),
            EventSubscription(InvestigationStatusChanged, on_status),
        ]

    def jobs(self, container: IncidentsContainer) -> Sequence[JobDefinition]:
        # Collection records failures per source; a crashed job is retried once.
        return [JobDefinition(COLLECT_JOB, container.collect_job(), retries=1)]


MODULE = IncidentsModule()
