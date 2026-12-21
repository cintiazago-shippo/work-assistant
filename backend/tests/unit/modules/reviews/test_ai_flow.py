"""S5.3 use cases: starting, settling and cancelling an AI review, with fakes (REV-FR-03)."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from types import TracebackType
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.reviews.application.ai_review import (
    MAX_FILE_LINES,
    PAUSED_REASON,
    AiReviewHandler,
)
from work_assistant.modules.reviews.application.ports import (
    Checkout,
    ContextFile,
    FoundPr,
    PrForReview,
    ReviewFile,
    ReviewsUnitOfWork,
    RunResult,
)
from work_assistant.modules.reviews.application.use_cases import GetQueueHandler, SyncState
from work_assistant.modules.reviews.domain.ai_review import AiReview
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequestId,
)
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

NOW = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
REF = PrRef("goshippo", "webhooks", 418)
PATCH = "@@ -10,2 +10,3 @@\n header = x\n-if header == expected:\n+if ok(header):\n+    log()\n"


class Clock:
    def now(self) -> datetime:
        return NOW

    def today(self) -> date:
        return NOW.date()

    def user_timezone(self) -> ZoneInfo:
        return ZoneInfo("UTC")


class Requests:
    def __init__(self) -> None:
        self.rows: dict[ReviewRequestId, ReviewRequest] = {}

    async def get(self, item_id: ReviewRequestId) -> ReviewRequest:
        if item_id not in self.rows:
            raise NotFound("no")
        return self.rows[item_id]

    async def active(self) -> list[ReviewRequest]:
        return [r for r in self.rows.values() if r.active]


class AiReviews:
    def __init__(self) -> None:
        self.rows: list[AiReview] = []

    async def add(self, review: AiReview) -> None:
        self.rows.append(review)

    async def save(self, review: AiReview) -> None:
        pass

    async def latest(self, request_id: str) -> AiReview | None:
        mine = [r for r in self.rows if r.request_id == request_id]
        return mine[-1] if mine else None

    async def latest_for(self, request_ids: list[str]) -> dict[str, AiReview]:
        return {i: r for i in request_ids if (r := await self.latest(i))}

    async def by_run(self, run_id: str) -> AiReview | None:
        return next((r for r in self.rows if r.run_id == run_id), None)


class NoDrafts:
    async def counts(self, request_ids: list[str]) -> dict[str, int]:
        return {}


class Uow:
    def __init__(self, requests: Requests, ai: AiReviews) -> None:
        self.reviews = requests
        self.ai_reviews = ai
        self.drafts = NoDrafts()

    async def __aenter__(self) -> "Uow":
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        pass


class Source:
    def __init__(self) -> None:
        self.files = (
            ReviewFile("webhooks/signing.py", "modified", 2, 1, PATCH),
            ReviewFile("logo.png", "added", 0, 0, None),
            ReviewFile("schema.json", "modified", MAX_FILE_LINES + 1, 0, "@@ -1 +1 @@\n+x\n"),
        )

    async def waiting_on_me(self) -> list[PrRef]:
        return [REF]

    async def details(self, pr: PrRef) -> FoundPr | None:
        return None

    async def login(self) -> str:
        return "cintia"

    async def for_review(self, pr: PrRef) -> PrForReview:
        return PrForReview(
            title="Webhook signature v2",
            author="ana",
            url="https://github.com/goshippo/webhooks/pull/418",
            body="Verifies both headers.",
            base="main",
            head="feat/sig",
            head_sha="a1",
            labels=("urgent",),
            files=self.files,
        )


@dataclass
class Checkouts:
    result: Checkout = field(default_factory=lambda: Checkout("/projects/webhooks", "a1"))

    async def fetch(self, pr: PrRef) -> Checkout:
        return self.result


@dataclass
class Agent:
    status: str = "running"
    output: object = None
    started: list[dict[str, object]] = field(default_factory=list)
    cancelled: list[str] = field(default_factory=list)

    async def start(
        self,
        *,
        request_id: str,
        title: str,
        instructions: str,
        checkout: Checkout,
        files: list[ContextFile],
    ) -> str:
        self.started.append(
            {"title": title, "checkout": checkout, "files": {f.name: f.text for f in files}}
        )
        return f"run-{len(self.started)}"

    async def result(self, run_id: str) -> RunResult:
        return RunResult(self.status, "it broke", self.output, 0.84)

    async def cancel(self, run_id: str) -> None:
        self.cancelled.append(run_id)
        self.status = "cancelled"


def facts() -> PrFacts:
    return PrFacts(
        url="u", title="Webhook signature v2", author="ana", author_is_bot=False, draft=False,
        labels=(), additions=2, deletions=1, changed_files=3, head_sha="a1",
        head_branch="feat/sig", ci=Ci.PASSING, stacked=0, to_me=True, teams=(),
    )  # fmt: skip


@dataclass
class World:
    requests: Requests
    ai_rows: AiReviews
    agent: Agent
    checkouts: Checkouts
    handler: AiReviewHandler
    queue: GetQueueHandler
    request: ReviewRequest


@pytest.fixture
def world() -> World:
    requests, ai_rows, agent, checkouts = Requests(), AiReviews(), Agent(), Checkouts()
    request = ReviewRequest.found(REF, facts(), requested_at=NOW - timedelta(hours=2), at=NOW)
    requests.rows[request.id] = request
    uow = cast("Callable[[], ReviewsUnitOfWork]", lambda: Uow(requests, ai_rows))
    handler = AiReviewHandler(uow, Source(), checkouts, agent, Clock())
    queue = GetQueueHandler(uow, Clock(), SyncState())
    return World(requests, ai_rows, agent, checkouts, handler, queue, request)


FINDING = {
    "file": "webhooks/signing.py",
    "line": 11,
    "side": "new",
    "severity": "major",
    "category": "security",
    "message": "Timing leak",
    "suggested_comment": "Could we use hmac.compare_digest here?",
}
OUTPUT = {
    "summary": "Verifies both headers.",
    "risk": {"level": "medium", "reason": "Auth path."},
    "findings": [FINDING, {**FINDING, "line": 40}],
}


async def test_rev_fr_03_start_gives_the_reviewer_the_pr_and_its_checkout(world: World) -> None:
    review = await world.handler.start(str(world.request.id))

    assert review.state == "running"
    assert review.checkout
    [started] = world.agent.started
    assert started["title"] == "Review goshippo/webhooks#418: Webhook signature v2"
    assert started["checkout"] == Checkout("/projects/webhooks", "a1")
    files = cast("dict[str, str]", started["files"])
    assert "Verifies both headers." in files["pr.md"]
    assert "- Labels: urgent" in files["pr.md"]
    assert "logo.png (added; binary or not diffed by GitHub)" in files["pr.md"]
    assert "schema.json (+2001 / -0: too large to show)" in files["pr.md"]
    assert "diff --git a/webhooks/signing.py" in files["diff.patch"]
    assert "schema.json" not in files["diff.patch"]
    with pytest.raises(InvariantViolation):
        await world.handler.start(str(world.request.id))  # one at a time

    q = await world.queue()
    assert q.items[0].ai is not None
    assert (q.items[0].ai.state, q.items[0].ai.run_id) == ("running", "run-1")


async def test_settle_keeps_the_findings_and_file_notes(world: World) -> None:
    await world.handler.start(str(world.request.id))
    world.agent.status, world.agent.output = "succeeded", OUTPUT

    await world.handler.settle("run-1")
    await world.handler.settle("run-1")  # the event and the check can both arrive: no harm

    review = await world.handler.latest(str(world.request.id))
    assert (review.state, review.risk, review.cost_usd) == ("done", "medium", 0.84)
    assert [(f.line, f.on_diff) for f in review.findings] == [(11, True), (40, False)]
    assert not review.stale
    world.request.refresh(
        replace(facts(), head_sha="a2"), requested_at=world.request.requested_at, at=NOW
    )
    assert (await world.handler.latest(str(world.request.id))).stale
    ai = (await world.queue()).items[0].ai
    assert ai is not None
    assert (ai.findings, ai.stale) == (2, True)
    again = await world.handler.start(str(world.request.id))  # run again on the new head
    assert again.run_id == "run-2"


async def test_a_quick_run_is_settled_right_after_starting(world: World) -> None:
    world.agent.status, world.agent.output = "succeeded", OUTPUT
    review = await world.handler.start(str(world.request.id))
    assert review.state == "done"


@pytest.mark.parametrize(
    ("status", "state", "error"),
    [
        ("failed", "failed", "it broke"),
        ("interrupted", "failed", "it broke"),
        ("paused", "failed", PAUSED_REASON),
        ("cancelled", "cancelled", None),
    ],
)
async def test_runs_that_dont_succeed(world: World, status: str, state: str, error: str) -> None:
    await world.handler.start(str(world.request.id))
    world.agent.status = status
    await world.handler.settle("run-1")
    review = await world.handler.latest(str(world.request.id))
    assert (review.state, review.error) == (state, error)
    assert world.agent.cancelled == (["run-1"] if status == "paused" else [])


async def test_without_a_clone_it_reviews_the_diff_and_says_why(world: World) -> None:
    world.checkouts.result = Checkout(note="no clone of goshippo/webhooks under ~/dev/projects")
    review = await world.handler.start(str(world.request.id))
    assert not review.checkout
    assert review.checkout_note == "no clone of goshippo/webhooks under ~/dev/projects"
    assert world.agent.started[0]["checkout"] == Checkout(note=review.checkout_note)


async def test_cancel_and_a_pr_that_left(world: World) -> None:
    with pytest.raises(InvariantViolation):
        await world.handler.cancel(str(world.request.id))
    await world.handler.start(str(world.request.id))
    cancelled = await world.handler.cancel(str(world.request.id))
    assert cancelled.state == "cancelled"
    assert world.agent.cancelled == ["run-1"]
    world.request.leave(at=NOW)
    with pytest.raises(InvariantViolation):
        await world.handler.start(str(world.request.id))
    with pytest.raises(NotFound):
        await world.handler.latest("review_request_0190a0a0-0000-7000-8000-000000000000")
