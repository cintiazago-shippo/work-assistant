"""S5.1 use cases: the sync, the queue and my actions, with a fake GitHub (REV-FR-01, 02)."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from types import TracebackType
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.reviews.application.ports import (
    FoundPr,
    PrForReview,
    ReviewsUnitOfWork,
    SourceUnavailable,
)
from work_assistant.modules.reviews.application.use_cases import (
    ActionsHandler,
    GetQueueHandler,
    Move,
    RefreshHandler,
    Snooze,
    SyncReviewsHandler,
    SyncState,
)
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequestId,
)
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

SP = ZoneInfo("America/Sao_Paulo")
NOW = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.at = now

    def now(self) -> datetime:
        return self.at

    def user_timezone(self) -> ZoneInfo:
        return SP

    def today(self) -> date:
        return self.at.date()


class Repo:
    def __init__(self) -> None:
        self.rows: dict[ReviewRequestId, ReviewRequest] = {}

    async def add(self, item: ReviewRequest) -> None:
        self.rows[item.id] = item

    async def save(self, item: ReviewRequest) -> None:
        self.rows[item.id] = item

    async def get(self, item_id: ReviewRequestId) -> ReviewRequest:
        if item_id not in self.rows:
            raise NotFound("no")
        return self.rows[item_id]

    async def by_prs(self, prs: list[PrRef]) -> dict[PrRef, ReviewRequest]:
        return {r.pr: r for r in self.rows.values() if r.pr in prs}

    async def active(self) -> list[ReviewRequest]:
        return [r for r in self.rows.values() if r.active]


class NoAiReviews:
    async def latest_for(self, request_ids: list[str]) -> dict[str, object]:
        return {}


class NoDrafts:
    async def counts(self, request_ids: list[str]) -> dict[str, int]:
        return {}


class Uow:
    def __init__(self, repo: Repo) -> None:
        self.reviews = repo
        self.ai_reviews = NoAiReviews()
        self.drafts = NoDrafts()
        self.commits = 0

    async def __aenter__(self) -> "Uow":
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1


def facts(n: int, **over: object) -> PrFacts:
    base = PrFacts(
        url=f"https://github.com/goshippo/api/pull/{n}",
        title=f"PR {n}",
        author="ana",
        author_is_bot=False,
        draft=False,
        labels=(),
        additions=50,
        deletions=10,
        changed_files=2,
        head_sha=f"sha{n}",
        head_branch=f"feat/{n}",
        ci=Ci.PASSING,
        stacked=0,
        to_me=True,
        teams=(),
    )
    return replace(base, **over)  # type: ignore[arg-type]


class Source:
    def __init__(self) -> None:
        self.prs: dict[PrRef, FoundPr] = {}
        self.down: SourceUnavailable | None = None

    def put(self, n: int, hours_ago: float = 1, **over: object) -> PrRef:
        ref = PrRef("goshippo", "api", n)
        self.prs[ref] = FoundPr(ref, facts(n, **over), NOW - timedelta(hours=hours_ago))
        return ref

    async def waiting_on_me(self) -> list[PrRef]:
        if self.down:
            raise self.down
        return list(self.prs)

    async def details(self, pr: PrRef) -> FoundPr | None:
        return self.prs.get(pr)

    async def login(self) -> str:
        return "cintia"

    async def for_review(self, pr: PrRef) -> PrForReview:
        raise NotImplementedError  # the AI review has its own tests


@dataclass
class World:
    source: Source
    repo: Repo
    clock: Clock
    sync: SyncReviewsHandler
    queue: GetQueueHandler
    actions: ActionsHandler


@pytest.fixture
def world() -> World:
    source, repo, clock, state = Source(), Repo(), Clock(NOW), SyncState()
    uow = cast("Callable[[], ReviewsUnitOfWork]", lambda: Uow(repo))
    queue = GetQueueHandler(uow, clock, state)
    return World(
        source,
        repo,
        clock,
        SyncReviewsHandler(uow, source, clock, state),
        queue,
        ActionsHandler(uow, clock, queue, time(4, 0)),
    )


async def test_rev_fr_01_sync_fills_the_queue_in_score_order(world: World) -> None:
    source = world.source
    sync = world.sync
    queue = world.queue
    source.put(1, hours_ago=2)
    source.put(2, hours_ago=20)
    source.put(3, hours_ago=5, draft=True)
    source.put(4, hours_ago=1, to_me=False, teams=("goshippo/payments",))

    await sync()
    q = await queue()

    assert [i.number for i in q.items] == [2, 1, 4]
    assert [i.number for i in q.drafts] == [3]
    assert q.synced_at == NOW
    assert q.sync.error is None
    top = q.items[0]
    assert top.score == 20 + 15 + 10 + 10
    assert top.reasons[0].label == "Waiting 20 h"
    assert q.items[2].teams == ("goshippo/payments",)
    assert not q.items[2].to_me


async def test_a_pr_leaves_and_comes_back(world: World) -> None:
    source = world.source
    repo = world.repo
    clock = world.clock
    sync = world.sync
    queue = world.queue
    ref = source.put(1)
    await sync()
    del source.prs[ref]
    await sync()
    assert (await queue()).items == ()
    assert len(repo.rows) == 1  # the row stays, inactive

    clock.at = NOW + timedelta(hours=3)
    source.put(1, hours_ago=-2)  # requested again an hour after NOW
    await sync()
    q = await queue()
    assert [i.number for i in q.items] == [1]
    assert q.items[0].requested_at == NOW + timedelta(hours=2)


async def test_github_down_keeps_the_last_queue_and_says_why(world: World) -> None:
    source = world.source
    clock = world.clock
    sync = world.sync
    queue = world.queue
    source.put(1)
    await sync()
    reset = NOW + timedelta(minutes=30)
    source.down = SourceUnavailable("GitHub is rate limiting", reset)
    clock.at = NOW + timedelta(minutes=5)
    await sync()
    q = await queue()
    assert [i.number for i in q.items] == [1]
    assert q.synced_at == NOW
    assert q.sync.error == "GitHub is rate limiting"
    assert q.sync.reset_at == reset

    source.down = None
    await sync()
    assert (await queue()).sync.error is None


async def test_refresh_syncs_then_answers(world: World) -> None:
    source = world.source
    sync = world.sync
    queue = world.queue
    source.put(7)
    q = await RefreshHandler(sync, queue)()
    assert [i.number for i in q.items] == [7]


async def test_snooze_until_new_commits_and_unsnooze(world: World) -> None:
    source = world.source
    sync = world.sync
    queue = world.queue
    actions = world.actions
    source.put(1)
    await sync()
    item_id = (await queue()).items[0].id

    q = await actions.snooze(Snooze(item_id, until_new_commits=True))
    assert q.items == ()
    assert q.snoozed == 1
    assert (await queue.snoozed()).items[0].snooze.until_new_commits  # type: ignore[union-attr]

    source.put(1, head_sha="new")
    await sync()
    assert [i.number for i in (await queue()).items] == [1]

    await actions.snooze(Snooze(item_id, until=NOW + timedelta(hours=1)))
    q = await actions.unsnooze(item_id)
    assert q.snoozed == 0
    with pytest.raises(InvariantViolation):
        await actions.snooze(Snooze(item_id))


async def test_move_puts_a_pr_where_i_want_until_it_leaves(world: World) -> None:
    source = world.source
    sync = world.sync
    queue = world.queue
    actions = world.actions
    for n, hours in ((1, 30), (2, 20), (3, 10)):
        source.put(n, hours_ago=hours)
    await sync()
    ids = {i.number: i.id for i in (await queue()).items}

    q = await actions.move(Move(ids[3], before_id=ids[1]))
    assert [i.number for i in q.items] == [3, 1, 2]
    assert q.items[0].moved
    q = await actions.move(Move(ids[3], after_id=ids[1]))
    assert [i.number for i in q.items] == [1, 3, 2]
    q = await actions.move(Move(ids[1], after_id=ids[2]))
    assert [i.number for i in q.items] == [3, 2, 1]
    with pytest.raises(InvariantViolation):
        await actions.move(Move(ids[1]))

    del source.prs[PrRef("goshippo", "api", 3)]
    await sync()
    source.put(3, hours_ago=10)
    await sync()
    assert not next(i for i in (await queue()).items if i.number == 3).moved


async def test_refresh_during_a_running_sync_syncs_again(world: World) -> None:
    gate = asyncio.Event()
    calls = 0
    original = world.source.waiting_on_me

    async def slow() -> list[PrRef]:
        nonlocal calls
        calls += 1
        if calls == 1:
            await gate.wait()
        return await original()

    world.source.waiting_on_me = slow  # type: ignore[method-assign]
    job = asyncio.create_task(world.sync(timestamp=1))
    await asyncio.sleep(0)
    world.source.put(9)  # arrives while the job runs with what it read before
    skipped = asyncio.create_task(world.sync(timestamp=2))  # a second cron run just skips
    refresh = asyncio.create_task(RefreshHandler(world.sync, world.queue)())
    await asyncio.sleep(0)
    gate.set()
    await job
    await skipped
    q = await refresh
    assert calls == 2
    assert [i.number for i in q.items] == [9]


async def test_s5_2_snooze_until_tomorrow_and_back_to_score_order(world: World) -> None:
    for n, hours in ((1, 30), (2, 20)):
        world.source.put(n, hours_ago=hours)
    await world.sync()
    ids = {i.number: i.id for i in (await world.queue()).items}

    await world.actions.snooze(Snooze(ids[1], until_tomorrow=True))
    [sleeping] = (await world.queue.snoozed()).items
    # NOW is Friday 15:00 in São Paulo; days start at 04:00
    assert sleeping.snooze is not None
    assert sleeping.snooze.until == datetime(2026, 12, 19, 4, 0, tzinfo=SP)
    with pytest.raises(InvariantViolation):
        await world.actions.snooze(Snooze(ids[2], until_tomorrow=True, until_new_commits=True))
    await world.actions.unsnooze(ids[1])

    q = await world.actions.move(Move(ids[2], before_id=ids[1]))
    assert [i.number for i in q.items] == [2, 1]
    q = await world.actions.unmove(ids[2])
    assert [i.number for i in q.items] == [1, 2]
    assert not q.items[1].moved
