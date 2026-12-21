"""Reviews module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.reviews.container import ReviewsContainer
from work_assistant.modules.reviews.domain.ai_review import (
    AiFindingHandled,
    AiReviewFinished,
    AiReviewStarted,
)
from work_assistant.modules.reviews.domain.draft import DraftCommentSaved
from work_assistant.modules.reviews.domain.review_request import (
    ReviewRequestChanged,
    ReviewRequested,
    ReviewRequestLeft,
    ReviewSubmitted,
)
from work_assistant.modules.reviews.infrastructure.tables import metadata
from work_assistant.modules.reviews.interface.router import build_router
from work_assistant.platform.agents.api import RunFinished, RunStatus, RunStatusChanged
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.values import WorkItemRef
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, JobDefinition, Module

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
                queue=container.queue(),
                refresh=container.refresh(),
                actions=container.actions(),
                ai=container.ai(),
                workspace=container.workspace(),
                submission=container.submission(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [
            ReviewRequested,
            ReviewRequestLeft,
            ReviewRequestChanged,
            AiReviewStarted,
            AiReviewFinished,
            AiFindingHandled,
            DraftCommentSaved,
            ReviewSubmitted,
        ]

    def event_handlers(self, container: ReviewsContainer) -> Sequence[EventSubscription[Any]]:
        ai = container.ai()

        def ours(owner: WorkItemRef | None) -> bool:
            return owner is not None and owner.module == "reviews"

        async def on_run_finished(event: RunFinished) -> None:
            if ours(event.owner):
                await ai.settle(event.aggregate_id)

        async def on_run_status(event: RunStatusChanged) -> None:
            # Paused by the daily agent budget: the review fails with that reason (S5.3)
            if event.status is RunStatus.PAUSED and ours(event.owner):
                await ai.settle(event.aggregate_id)

        return [
            EventSubscription(RunFinished, on_run_finished),
            EventSubscription(RunStatusChanged, on_run_status),
        ]

    def jobs(self, container: ReviewsContainer) -> Sequence[JobDefinition]:
        return [JobDefinition("reviews.sync", container.sync(), retries=0, cron=SYNC_CRON)]


MODULE = ReviewsModule()
