"""Impact module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence

import structlog
from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.impact.container import ImpactContainer
from work_assistant.modules.impact.domain.delivery import DeliveryImported, DeliveryLinked
from work_assistant.modules.impact.domain.import_run import EVENT_TYPES as IMPORT_EVENT_TYPES
from work_assistant.modules.impact.domain.review import ReviewRecorded
from work_assistant.modules.impact.infrastructure.tables import metadata
from work_assistant.modules.impact.interface.router import build_router
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import JobDefinition, Module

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
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return (DeliveryImported, DeliveryLinked, ReviewRecorded, *IMPORT_EVENT_TYPES)

    def jobs(self, container: ImpactContainer) -> Sequence[JobDefinition]:
        # The handler catches GitHub's errors itself and keeps what it has: no retries.
        return [JobDefinition("impact.import", container.importer(), retries=0, cron=IMPORT_CRON)]

    async def on_startup(self, container: ImpactContainer) -> None:
        try:  # the first import (6 months back) starts a minute later; Refresh is always there
            await container.start_if_never_ran()()
        except Exception:
            log.warning("impact.first_import_failed_to_start", exc_info=True)

    async def on_shutdown(self, container: ImpactContainer) -> None:
        await container.importer().stop()


MODULE = ImpactModule()
