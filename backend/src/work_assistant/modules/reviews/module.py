"""Reviews module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.reviews.container import ReviewsContainer
from work_assistant.modules.reviews.domain.review_request import (
    ReviewRequestChanged,
    ReviewRequested,
    ReviewRequestLeft,
)
from work_assistant.modules.reviews.infrastructure.tables import metadata
from work_assistant.modules.reviews.interface.router import build_router
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import JobDefinition, Module

#: Every 5 minutes (P1); also on "Refresh".
SYNC_CRON = "*/5 * * * *"


class ReviewsModule(Module[ReviewsContainer]):
    name = "reviews"
    schema = "reviews"

    def create_container(self, core: CoreContainer) -> ReviewsContainer:
        return ReviewsContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: ReviewsContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                queue=container.queue(), refresh=container.refresh(), actions=container.actions()
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [ReviewRequested, ReviewRequestLeft, ReviewRequestChanged]

    def jobs(self, container: ReviewsContainer) -> Sequence[JobDefinition]:
        return [JobDefinition("reviews.sync", container.sync(), retries=0, cron=SYNC_CRON)]


MODULE = ReviewsModule()
