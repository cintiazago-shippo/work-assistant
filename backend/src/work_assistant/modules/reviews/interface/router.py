"""HTTP adapter for the review queue (S5.1). Translates requests to use cases; no rules here."""

from dataclasses import fields
from datetime import datetime

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel

from work_assistant.modules.reviews.application.use_cases import (
    ActionsHandler,
    GetQueueHandler,
    Move,
    QueueView,
    RefreshHandler,
    ReviewItemView,
    Snooze,
)


class ReasonResponse(BaseModel):
    label: str
    points: int


class SnoozeResponse(BaseModel):
    until: datetime | None
    until_new_commits: bool


class ReviewItemResponse(BaseModel):
    id: str
    owner: str
    repo: str
    number: int
    url: str
    title: str
    author: str
    author_is_bot: bool
    to_me: bool
    teams: list[str]
    requested_at: datetime
    waiting_hours: float
    additions: int
    deletions: int
    changed_files: int
    ci: str
    labels: list[str]
    draft: bool
    stacked: int
    status: str
    score: int
    reasons: list[ReasonResponse]
    moved: bool
    snooze: SnoozeResponse | None

    @staticmethod
    def of(v: ReviewItemView) -> "ReviewItemResponse":
        return ReviewItemResponse(
            **{
                **{f.name: getattr(v, f.name) for f in fields(v)},
                "teams": list(v.teams),
                "labels": list(v.labels),
                "reasons": [ReasonResponse(label=r.label, points=r.points) for r in v.reasons],
                "snooze": (
                    SnoozeResponse(
                        until=v.snooze.until, until_new_commits=v.snooze.until_new_commits
                    )
                    if v.snooze
                    else None
                ),
            }
        )


class SyncResponse(BaseModel):
    running: bool
    error: str | None
    reset_at: datetime | None


class QueueResponse(BaseModel):
    items: list[ReviewItemResponse]
    drafts: list[ReviewItemResponse]
    snoozed: int
    synced_at: datetime | None
    sync: SyncResponse

    @staticmethod
    def of(v: QueueView) -> "QueueResponse":
        return QueueResponse(
            items=[ReviewItemResponse.of(i) for i in v.items],
            drafts=[ReviewItemResponse.of(i) for i in v.drafts],
            snoozed=v.snoozed,
            synced_at=v.synced_at,
            sync=SyncResponse(running=v.sync.running, error=v.sync.error, reset_at=v.sync.reset_at),
        )


class SnoozedResponse(BaseModel):
    items: list[ReviewItemResponse]


class SnoozeRequest(BaseModel):
    """Until a time, until tomorrow (the next ``WA_DAY_STARTS_AT``) or until new commits are
    pushed: one of the three."""

    until: AwareDatetime | None = None
    until_tomorrow: bool = False
    until_new_commits: bool = False


class MoveRequest(BaseModel):
    """Just above ``before_id`` or just below ``after_id`` (one of the two)."""

    before_id: str | None = None
    after_id: str | None = None


def build_router(
    queue: GetQueueHandler, refresh: RefreshHandler, actions: ActionsHandler
) -> APIRouter:
    router = APIRouter()

    @router.get("/queue", response_model=QueueResponse, operation_id="getReviewQueue")
    async def get_queue() -> QueueResponse:
        """PRs waiting on my review, in priority order (REV-FR-01, 02)."""
        return QueueResponse.of(await queue())

    @router.get("/queue/snoozed", response_model=SnoozedResponse, operation_id="getSnoozedReviews")
    async def get_snoozed() -> SnoozedResponse:
        return SnoozedResponse(
            items=[ReviewItemResponse.of(i) for i in (await queue.snoozed()).items]
        )

    @router.post("/queue:refresh", response_model=QueueResponse, operation_id="refreshReviewQueue")
    async def post_refresh() -> QueueResponse:
        """Sync with GitHub now, then the queue."""
        return QueueResponse.of(await refresh())

    @router.post("/{item_id}:snooze", response_model=QueueResponse, operation_id="snoozeReview")
    async def post_snooze(item_id: str, body: SnoozeRequest) -> QueueResponse:
        cmd = Snooze(
            item_id,
            until=body.until,
            until_tomorrow=body.until_tomorrow,
            until_new_commits=body.until_new_commits,
        )
        return QueueResponse.of(await actions.snooze(cmd))

    @router.post("/{item_id}:unsnooze", response_model=QueueResponse, operation_id="unsnoozeReview")
    async def post_unsnooze(item_id: str) -> QueueResponse:
        return QueueResponse.of(await actions.unsnooze(item_id))

    @router.post("/{item_id}:unmove", response_model=QueueResponse, operation_id="unmoveReview")
    async def post_unmove(item_id: str) -> QueueResponse:
        """Back to score order."""
        return QueueResponse.of(await actions.unmove(item_id))

    @router.post("/{item_id}:move", response_model=QueueResponse, operation_id="moveReview")
    async def post_move(item_id: str, body: MoveRequest) -> QueueResponse:
        cmd = Move(item_id, before_id=body.before_id, after_id=body.after_id)
        return QueueResponse.of(await actions.move(cmd))

    return router
