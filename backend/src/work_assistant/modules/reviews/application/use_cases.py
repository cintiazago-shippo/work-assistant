"""Use cases of the review queue (S5.1: REV-FR-01, 02)."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time
from typing import Literal

import structlog

from work_assistant.modules.reviews.application.ai_review import AiSummaryView, summary_view
from work_assistant.modules.reviews.application.ports import (
    FoundPr,
    ReviewSource,
    ReviewsUnitOfWork,
    SourceUnavailable,
)
from work_assistant.modules.reviews.domain.ai_review import AiReview
from work_assistant.modules.reviews.domain.queue import (
    Queue,
    QueueItem,
    key_between,
    next_day_start,
    order,
)
from work_assistant.modules.reviews.domain.review_request import (
    PrRef,
    ReviewRequest,
    ReviewRequestId,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvariantViolation

log = structlog.get_logger(__name__)

#: PR details read at once during a sync.
PARALLEL_READS = 4


@dataclass
class SyncState:
    """The last sync, kept in memory (one per app); the page shows it."""

    synced_at: datetime | None = None
    error: str | None = None
    reset_at: datetime | None = None
    running: bool = False


# --- views ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReasonView:
    label: str
    points: int


@dataclass(frozen=True, slots=True)
class SnoozeView:
    until: datetime | None
    until_new_commits: bool


@dataclass(frozen=True, slots=True)
class ReviewItemView:
    id: str
    owner: str
    repo: str
    number: int
    url: str
    title: str
    author: str
    author_is_bot: bool
    to_me: bool
    teams: tuple[str, ...]
    requested_at: datetime
    waiting_hours: float
    additions: int
    deletions: int
    changed_files: int
    ci: str
    labels: tuple[str, ...]
    draft: bool
    stacked: int
    status: str
    score: int
    reasons: tuple[ReasonView, ...]
    moved: bool
    snooze: SnoozeView | None
    #: The latest AI review (S5.3), or None.
    ai: AiSummaryView | None = None
    #: My draft comments on it (S5.4).
    drafts: int = 0


@dataclass(frozen=True, slots=True)
class SyncView:
    running: bool
    error: str | None
    reset_at: datetime | None


@dataclass(frozen=True, slots=True)
class QueueView:
    items: tuple[ReviewItemView, ...]
    drafts: tuple[ReviewItemView, ...]
    snoozed: int
    synced_at: datetime | None
    sync: SyncView


@dataclass(frozen=True, slots=True)
class SnoozedView:
    items: tuple[ReviewItemView, ...]


def _view(item: QueueItem, ai: AiReview | None = None, drafts: int = 0) -> ReviewItemView:
    r, f = item.request, item.request.facts
    return ReviewItemView(
        id=str(r.id),
        owner=r.pr.owner,
        repo=r.pr.repo,
        number=r.pr.number,
        url=f.url,
        title=f.title,
        author=f.author,
        author_is_bot=f.author_is_bot,
        to_me=f.to_me,
        teams=f.teams,
        requested_at=r.requested_at,
        waiting_hours=round(item.score.waiting_hours, 1),
        additions=f.additions,
        deletions=f.deletions,
        changed_files=f.changed_files,
        ci=f.ci.value,
        labels=f.labels,
        draft=f.draft,
        stacked=f.stacked,
        status=r.status,
        score=item.score.total,
        reasons=tuple(ReasonView(x.label, x.points) for x in item.score.reasons),
        moved=r.order_key is not None,
        snooze=SnoozeView(r.snooze.until, r.snooze.until is None) if r.snooze else None,
        ai=summary_view(ai, f.head_sha) if ai else None,
        drafts=drafts,
    )


# --- sync -------------------------------------------------------------------------------


class SyncReviewsHandler:
    """Reads the PRs waiting on me and updates the queue, one sync at a time. The scheduled
    job skips if one is running; *Refresh* waits for it, then syncs again, so it always
    shows GitHub as it is now."""

    def __init__(
        self,
        uow: Callable[[], ReviewsUnitOfWork],
        source: ReviewSource,
        clock: Clock,
        state: SyncState,
    ) -> None:
        self._uow = uow
        self._source = source
        self._clock = clock
        self._state = state
        self._lock = asyncio.Lock()

    async def __call__(self, timestamp: int | None = None) -> None:
        """Also the ``reviews.sync`` job (every 5 minutes, ``timestamp`` from the cron)."""
        if timestamp is not None and self._lock.locked():
            return
        async with self._lock:
            self._state.running = True
            try:
                await self._sync()
            finally:
                self._state.running = False

    async def _sync(self) -> None:
        try:
            refs = await self._source.waiting_on_me()
            limit = asyncio.Semaphore(PARALLEL_READS)

            async def read(ref: PrRef) -> FoundPr | None:
                async with limit:
                    return await self._source.details(ref)

            found = [f for f in await asyncio.gather(*(read(r) for r in refs)) if f]
        except SourceUnavailable as error:
            self._state.error = str(error)
            self._state.reset_at = error.reset_at
            log.info("reviews.sync_unavailable", reason=str(error))
            return
        now = self._clock.now()
        async with self._uow() as uow:
            known = await uow.reviews.by_prs([f.pr for f in found])
            for f in found:
                existing = known.get(f.pr)
                if existing is None:
                    await uow.reviews.add(
                        ReviewRequest.found(f.pr, f.facts, requested_at=f.requested_at, at=now)
                    )
                else:
                    existing.refresh(f.facts, requested_at=f.requested_at, at=now)
                    await uow.reviews.save(existing)
            still = {f.pr for f in found}
            for item in await uow.reviews.active():
                if item.pr not in still:
                    item.leave(at=now)
                    await uow.reviews.save(item)
            await uow.commit()
        self._state.synced_at = now
        self._state.error = None
        self._state.reset_at = None


# --- queries ----------------------------------------------------------------------------


class GetQueueHandler:
    def __init__(
        self,
        uow: Callable[[], ReviewsUnitOfWork],
        clock: Clock,
        state: SyncState,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._state = state

    async def __call__(self) -> QueueView:
        q, ai, drafts = await self._queue()
        s = self._state

        def view(i: QueueItem) -> ReviewItemView:
            key = str(i.request.id)
            return _view(i, ai.get(key), drafts.get(key, 0))

        return QueueView(
            items=tuple(view(i) for i in q.items),
            drafts=tuple(view(i) for i in q.drafts),
            snoozed=len(q.snoozed),
            synced_at=s.synced_at,
            sync=SyncView(s.running, s.error, s.reset_at),
        )

    async def snoozed(self) -> SnoozedView:
        q, ai, drafts = await self._queue()
        return SnoozedView(
            tuple(
                _view(i, ai.get(str(i.request.id)), drafts.get(str(i.request.id), 0))
                for i in q.snoozed
            )
        )

    async def _queue(self) -> tuple[Queue, dict[str, AiReview], dict[str, int]]:
        async with self._uow() as uow:
            active = await uow.reviews.active()
            ids = [str(r.id) for r in active]
            ai = await uow.ai_reviews.latest_for(ids)
            drafts = await uow.drafts.counts(ids)
        return order(active, self._clock.now(), self._clock.user_timezone()), ai, drafts


class RefreshHandler:
    """``POST /reviews/queue:refresh``: sync now, then the queue."""

    def __init__(self, sync: SyncReviewsHandler, queue: GetQueueHandler) -> None:
        self._sync = sync
        self._queue = queue

    async def __call__(self) -> QueueView:
        await self._sync()
        return await self._queue()


# --- my actions -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Snooze:
    """One of: until a time, until tomorrow (the next work day's start), until new commits."""

    id: str
    until: datetime | None = None
    until_tomorrow: bool = False
    until_new_commits: bool = False


@dataclass(frozen=True, slots=True)
class Move:
    id: str
    #: Put it just above this one, or just below ``after_id``.
    before_id: str | None = None
    after_id: str | None = None


class ActionsHandler:
    """Snooze, unsnooze and move (manual order)."""

    def __init__(
        self,
        uow: Callable[[], ReviewsUnitOfWork],
        clock: Clock,
        queue: GetQueueHandler,
        day_starts_at: time,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._queue = queue
        self._day_starts_at = day_starts_at

    async def snooze(self, cmd: Snooze) -> QueueView:
        if [cmd.until is not None, cmd.until_tomorrow, cmd.until_new_commits].count(True) != 1:
            raise InvariantViolation(
                "snooze until a time, until tomorrow or until new commits: one of them"
            )
        now = self._clock.now()
        async with self._uow() as uow:
            item = await uow.reviews.get(ReviewRequestId.parse(cmd.id))
            if cmd.until_new_commits:
                item.snooze_until_new_commits(at=now)
            else:
                until = cmd.until or next_day_start(
                    now, self._day_starts_at, self._clock.user_timezone()
                )
                item.snooze_until(until, at=now)
            await uow.reviews.save(item)
            await uow.commit()
        return await self._queue()

    async def unsnooze(self, item_id: str) -> QueueView:
        async with self._uow() as uow:
            item = await uow.reviews.get(ReviewRequestId.parse(item_id))
            item.unsnooze(at=self._clock.now())
            await uow.reviews.save(item)
            await uow.commit()
        return await self._queue()

    async def unmove(self, item_id: str) -> QueueView:
        async with self._uow() as uow:
            item = await uow.reviews.get(ReviewRequestId.parse(item_id))
            item.unmove(at=self._clock.now())
            await uow.reviews.save(item)
            await uow.commit()
        return await self._queue()

    async def move(self, cmd: Move) -> QueueView:
        if (cmd.before_id is None) == (cmd.after_id is None):
            raise InvariantViolation("move before one PR or after one, not both")
        now = self._clock.now()
        async with self._uow() as uow:
            item = await uow.reviews.get(ReviewRequestId.parse(cmd.id))
            q = order(await uow.reviews.active(), now, self._clock.user_timezone())
            group = list(q.drafts if item.facts.draft else q.items)
            others = [i for i in group if i.request.id != item.id]
            target_id = cmd.before_id or cmd.after_id
            at = next((n for n, i in enumerate(others) if str(i.request.id) == target_id), None)
            if at is None:
                raise InvariantViolation("move next to a PR in the same list")
            side: Literal["before", "after"] = "before" if cmd.before_id else "after"
            above = (
                others[at - 1]
                if side == "before" and at > 0
                else (others[at] if side == "after" else None)
            )
            below = (
                others[at]
                if side == "before"
                else (others[at + 1] if at + 1 < len(others) else None)
            )
            item.move(
                key_between(above.key if above else None, below.key if below else None), at=now
            )
            await uow.reviews.save(item)
            await uow.commit()
        return await self._queue()
