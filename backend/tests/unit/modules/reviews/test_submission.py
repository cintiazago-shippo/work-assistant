"""S5.5: posting my review — the rules, moved lines, exactly the ticked drafts, only on Post
(REV-FR-05, SEC-NFR-16)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from types import TracebackType
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.reviews.application.ports import (
    LineComment,
    PrForReview,
    ReviewFile,
    ReviewPostFailed,
    ReviewsUnitOfWork,
)
from work_assistant.modules.reviews.application.submission import (
    Post,
    Submission,
    SubmissionHandler,
)
from work_assistant.modules.reviews.domain.diff import hunks
from work_assistant.modules.reviews.domain.draft import DraftComment
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequestId,
    ReviewRequestLeft,
    ReviewSubmitted,
)
from work_assistant.modules.reviews.domain.submission import check_review, flags, line_texts
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound

NOW = datetime(2026, 12, 21, 16, 0, tzinfo=UTC)
REF = PrRef("goshippo", "webhooks", 701)
PATCH = "@@ -1,3 +1,3 @@\n a\n-return sig == expected\n+return v2 == expected\n c\n"


def facts(head: str = "h1") -> PrFacts:
    return PrFacts(
        url="https://github.com/goshippo/webhooks/pull/701", title="Webhook signature v2",
        author="ana", author_is_bot=False, draft=False, labels=(), additions=1, deletions=1,
        changed_files=1, head_sha=head, head_branch="sig", ci=Ci.PASSING, stacked=0,
        to_me=True, teams=(),
    )  # fmt: skip


def draft(line: int | None, *, text: str | None = None, head: str = "h1", side: str = "new",
          body: str = "Why?", file: str = "signing.py") -> DraftComment:  # fmt: skip
    return DraftComment.write(
        request_id="r", file=file, line=line, side=side, body=body, head_sha=head, at=NOW,
        line_text=text,
    )  # fmt: skip


# --- domain ---------------------------------------------------------------------------


def test_review_rules() -> None:
    assert check_review("APPROVE", "  ", 0) == ""
    assert check_review("COMMENT", "", 1) == ""
    assert check_review("REQUEST_CHANGES", " Please fix ", 0) == "Please fix"
    for event, body, ticked in (("REQUEST_CHANGES", "", 2), ("COMMENT", " ", 0), ("MERGE", "x", 0)):
        with pytest.raises(InvalidValue):
            check_review(event, body, ticked)


def test_moved_lines_by_their_text() -> None:
    lines = {"signing.py": line_texts(hunks(PATCH))}
    assert lines["signing.py"] == {
        ("new", 1): "a",
        ("old", 2): "return sig == expected",
        ("new", 2): "return v2 == expected",
        ("new", 3): "c",
    }
    same = draft(2, text="old text", head="h2")  # written on the current head: not checked
    kept = draft(2, text="return v2 == expected")
    changed = draft(2, text="return v1 == expected")
    gone = draft(9, text="x")
    unknown = draft(3)  # no text kept (written before S5.5)
    removed = draft(2, text="return sig == expected", side="old")
    on_file = draft(None)
    left = draft(None, file="old.py")
    found = {f.draft_id: f.reason for f in flags(
        [same, kept, changed, gone, unknown, removed, on_file, left], "h2", lines)}  # fmt: skip
    assert found == {
        str(changed.id): "the line changed since you wrote this",
        str(gone.id): "the line is no longer in the diff",
        str(unknown.id): "written on an older commit",
        str(left.id): "the file is no longer in this PR",
    }
    assert draft(None, text="ignored").line_text is None


def test_submitted_leaves_and_comes_back_only_on_a_newer_request() -> None:
    item = ReviewRequest.found(REF, facts(), requested_at=NOW - timedelta(hours=3), at=NOW)
    item.pull_events()
    item.submitted("APPROVE", comments=2, url="https://x/review", at=NOW)
    events = item.pull_events()
    assert [type(e) for e in events] == [ReviewSubmitted, ReviewRequestLeft]
    record = cast("ReviewSubmitted", events[0]).activity()
    assert record.kind == "reviews.review_submitted"
    assert record.summary == "Reviewed goshippo/webhooks#701 · Approved · 2 comments"
    assert (item.active, item.status, item.submitted_at) == (False, "approved", NOW)

    item.refresh(facts(), requested_at=NOW - timedelta(hours=3), at=NOW + timedelta(minutes=5))
    assert not item.active  # the sync still sees the request I answered
    item.refresh(facts("h2"), requested_at=NOW + timedelta(hours=1), at=NOW + timedelta(hours=1))
    assert (item.active, item.status) == (True, "pending")  # asked again
    with pytest.raises(InvariantViolation):
        item.submitted("MERGE", comments=0, url="", at=NOW)


# --- use cases ------------------------------------------------------------------------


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

    async def save(self, item: ReviewRequest) -> None:
        pass


class Drafts:
    def __init__(self) -> None:
        self.rows: list[DraftComment] = []

    async def for_request(self, request_id: str) -> list[DraftComment]:
        return [d for d in self.rows if d.request_id == request_id]

    async def remove(self, draft: DraftComment) -> None:
        self.rows = [d for d in self.rows if d.id != draft.id]


class Uow:
    def __init__(self, requests: Requests, drafts: Drafts) -> None:
        self.reviews = requests
        self.drafts = drafts

    async def __aenter__(self) -> "Uow":
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        pass


@dataclass
class Source:
    head: str = "h1"

    async def waiting_on_me(self) -> list[PrRef]:
        return []

    async def details(self, pr: PrRef) -> None:
        return None

    async def for_review(self, pr: PrRef) -> PrForReview:
        return PrForReview(
            title="t", author="ana", url="u", body="", base="main", head="sig",
            head_sha=self.head, labels=(),
            files=(ReviewFile("signing.py", "modified", 1, 1, PATCH),),
        )  # fmt: skip

    async def login(self) -> str:
        return "cintia"


@dataclass
class Writer:
    reviews: list[dict[str, object]] = field(default_factory=list)
    file_comments: list[str] = field(default_factory=list)
    fail_review: bool = False
    fail_files: bool = False

    async def submit(
        self, pr: PrRef, *, commit_id: str, event: str, body: str, comments: list[LineComment]
    ) -> str:
        if self.fail_review:
            raise ReviewPostFailed("GitHub answered 422: can't approve your own PR")
        self.reviews.append(
            {"commit": commit_id, "event": event, "body": body, "comments": comments}
        )
        return "https://github.com/goshippo/webhooks/pull/701#pullrequestreview-1"

    async def file_comment(self, pr: PrRef, *, commit_id: str, file: str, body: str) -> None:
        if self.fail_files:
            raise ReviewPostFailed("GitHub answered 422")
        self.file_comments.append(f"{file}: {body}")


@dataclass
class World:
    request: ReviewRequest
    drafts: Drafts
    source: Source
    writer: Writer
    handler: SubmissionHandler

    @property
    def rid(self) -> str:
        return str(self.request.id)

    def add(self, line: int | None, **kw: object) -> str:
        d = DraftComment.write(
            request_id=self.rid, file="signing.py", line=line, side="new",
            body=str(kw.get("body", "Why?")), head_sha=str(kw.get("head", "h1")), at=NOW,
            line_text=cast("str | None", kw.get("text")),
        )  # fmt: skip
        self.drafts.rows.append(d)
        return str(d.id)


@pytest.fixture
def world() -> World:
    requests, drafts, source, writer = Requests(), Drafts(), Source(), Writer()
    request = ReviewRequest.found(REF, facts(), requested_at=NOW - timedelta(hours=2), at=NOW)
    requests.rows[request.id] = request
    uow = cast("Callable[[], ReviewsUnitOfWork]", lambda: Uow(requests, drafts))
    return World(request, drafts, source, writer, SubmissionHandler(uow, source, writer, Clock()))


async def test_rev_fr_05_preview_posts_nothing_and_post_sends_exactly_the_ticked(
    world: World,
) -> None:
    line = world.add(2, body="Use compare_digest", text="return v2 == expected")
    on_file = world.add(None, body="Add a test?")
    world.add(3, body="Keep me")
    preview = await world.handler.preview(
        Submission(world.rid, "REQUEST_CHANGES", " Two things ", [line, on_file])
    )
    assert (preview.login, preview.head_sha, preview.body, preview.kept) == (
        "cintia", "h1", "Two things", 1,
    )  # fmt: skip
    assert [(c.file, c.line, c.flagged) for c in preview.comments] == [
        ("signing.py", 2, False), ("signing.py", None, False),
    ]  # fmt: skip
    assert world.writer.reviews == []  # the preview posts nothing

    posted = await world.handler.post(
        Post(world.rid, "REQUEST_CHANGES", "Two things", [line, on_file], "h1")
    )
    assert world.writer.reviews == [{
        "commit": "h1", "event": "REQUEST_CHANGES", "body": "Two things",
        "comments": [LineComment("signing.py", 2, "new", "Use compare_digest")],
    }]  # fmt: skip
    assert world.writer.file_comments == ["signing.py: Add a test?"]
    assert (posted.posted, posted.kept, posted.failed) == (2, 1, ())
    assert [d.body for d in world.drafts.rows] == ["Keep me"]
    assert (world.request.active, world.request.status) == (False, "changes_requested")


async def test_moved_lines_must_be_checked_and_the_head_must_match(world: World) -> None:
    world.source.head = "h2"
    moved = world.add(2, text="return v1 == expected")
    preview = await world.handler.preview(Submission(world.rid, "COMMENT", "", [moved]))
    assert preview.comments[0].reason == "the line changed since you wrote this"
    with pytest.raises(InvariantViolation, match="need checking"):
        await world.handler.post(Post(world.rid, "COMMENT", "", [moved], "h2"))
    with pytest.raises(InvariantViolation, match="new commits since the preview"):
        await world.handler.post(Post(world.rid, "COMMENT", "", [moved], "h1", [moved]))
    assert world.writer.reviews == []
    await world.handler.post(Post(world.rid, "COMMENT", "", [moved], "h2", [moved]))
    assert len(world.writer.reviews) == 1


async def test_failures_lose_nothing(world: World) -> None:
    line = world.add(2, text="return v2 == expected")
    on_file = world.add(None, body="Add a test?")
    world.writer.fail_review = True
    with pytest.raises(InvariantViolation, match="can't approve your own PR"):
        await world.handler.post(Post(world.rid, "APPROVE", "", [line, on_file], "h1"))
    assert len(world.drafts.rows) == 2
    assert world.request.active

    world.writer.fail_review, world.writer.fail_files = False, True
    posted = await world.handler.post(Post(world.rid, "APPROVE", "", [line, on_file], "h1"))
    assert (posted.posted, posted.kept) == (1, 1)
    assert posted.failed == ("signing.py: GitHub answered 422",)
    assert [str(d.id) for d in world.drafts.rows] == [on_file]  # stays a draft
    assert world.request.status == "approved"


async def test_stale_ticks_and_a_pr_that_left(world: World) -> None:
    with pytest.raises(InvalidValue):
        await world.handler.preview(Submission(world.rid, "APPROVE", "", ["draft_comment_x"]))
    world.request.leave(at=NOW)
    with pytest.raises(InvariantViolation, match="no longer waiting"):
        await world.handler.preview(Submission(world.rid, "APPROVE", "", []))
