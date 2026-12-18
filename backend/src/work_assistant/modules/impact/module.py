"""Impact module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence
from typing import Any

import structlog
from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.impact.application.rating import RATE_CRON
from work_assistant.modules.impact.container import ImpactContainer
from work_assistant.modules.impact.domain.curation import DeliveryCurated
from work_assistant.modules.impact.domain.delivery import DeliveryImported, DeliveryLinked
from work_assistant.modules.impact.domain.import_run import EVENT_TYPES as IMPORT_EVENT_TYPES
from work_assistant.modules.impact.domain.import_run import ImportFinished
from work_assistant.modules.impact.domain.rating import EVENT_TYPES as RATING_EVENT_TYPES
from work_assistant.modules.impact.domain.review import ReviewRecorded
from work_assistant.modules.impact.infrastructure.tables import metadata
from work_assistant.modules.impact.interface.router import build_router
from work_assistant.platform.agents.api import RunFinished, RunStatus, RunStatusChanged
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, JobDefinition, Module

log = structlog.get_logger(__name__)

#: The daily import, user's timezone (IMP-FR-01).
IMPORT_CRON = "10 7 * * *"


class ImpactModule(Module[ImpactContainer]):
    name = "impact"
    schema = "impact"

    def create_container(self, core: CoreContainer) -> ImpactContainer:
        return ImpactContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: ImpactContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                deliveries=container.deliveries(),
                tickets=container.tickets(),
                reviews=container.reviews(),
                summary=container.summary(),
                status=container.status(),
                refresh=container.refresh(),
                rate=container.rate(),
                set_my_level=container.set_my_level(),
                report=container.report(),
                curate=container.curate(),
                deck=container.deck(),
                export_deck=container.export_deck(),
                get_settings=container.get_settings(),
                set_settings=container.set_settings(),
                get_whats_next=container.get_whats_next(),
                set_whats_next=container.set_whats_next(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return (
            DeliveryImported,
            DeliveryLinked,
            ReviewRecorded,
            *IMPORT_EVENT_TYPES,
            *RATING_EVENT_TYPES,
            DeliveryCurated,
        )

    def event_handlers(self, container: ImpactContainer) -> Sequence[EventSubscription[Any]]:
        rating_run, batch = container.rating_run(), container.rate_batch()

        async def on_run_finished(event: RunFinished) -> None:
            if _rates(event.owner):
                await rating_run(event.aggregate_id)

        async def on_run_status(event: RunStatusChanged) -> None:
            # Paused by the daily agent budget: postponed (not a failure), and the run cancelled
            if event.status is RunStatus.PAUSED and _rates(event.owner):
                await rating_run(event.aggregate_id)

        async def on_import_finished(_: ImportFinished) -> None:
            batch.start()  # rate what the import added (S3.5.3)

        return [
            EventSubscription(RunFinished, on_run_finished),
            EventSubscription(RunStatusChanged, on_run_status),
            EventSubscription(ImportFinished, on_import_finished),
        ]

    def jobs(self, container: ImpactContainer) -> Sequence[JobDefinition]:
        # The handlers catch GitHub's / the agents' errors themselves: no retries.
        return [
            JobDefinition("impact.import", container.importer(), retries=0, cron=IMPORT_CRON),
            JobDefinition("impact.rate", container.rate_batch(), retries=0, cron=RATE_CRON),
        ]

    async def on_startup(self, container: ImpactContainer) -> None:
        try:  # the first import (6 months back) starts a minute later; Refresh is always there
            await container.start_if_never_ran()()
        except Exception:
            log.warning("impact.first_import_failed_to_start", exc_info=True)
        try:  # ratings whose run ended while the app was closed
            await container.rating_run().settle_all()
        except Exception:
            log.warning("impact.settle_ratings_failed", exc_info=True)

    async def on_shutdown(self, container: ImpactContainer) -> None:
        await container.importer().stop()
        await container.rate_batch().stop()


def _rates(owner: object) -> bool:
    """A run of ours: the ``complexity-rater`` for a delivery."""
    return getattr(owner, "module", None) == "impact" and getattr(owner, "type", None) == "delivery"


MODULE = ImpactModule()
