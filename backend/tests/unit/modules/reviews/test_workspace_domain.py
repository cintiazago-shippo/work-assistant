"""S5.4 domain: hunks, draft comments, finding outcomes, in-progress status (REV-FR-04)."""

from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.modules.reviews.domain.ai_review import AiReview, AiState
from work_assistant.modules.reviews.domain.diff import DiffLine, diff_lines, hunks
from work_assistant.modules.reviews.domain.draft import MAX_BODY, DraftComment
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

AT = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)
PATCH = (
    "@@ -10,3 +10,3 @@ def f():\n a\n-b\n+B\n c\n\\ No newline at end of file\n"
    "@@ -40 +40,2 @@\n x\n+y"
)


def test_hunks_number_both_sides() -> None:
    first, second = hunks(PATCH)
    assert first.header == "@@ -10,3 +10,3 @@ def f():"
    assert first.lines == (
        DiffLine("ctx", 10, 10, "a"),
        DiffLine("del", 11, None, "b"),
        DiffLine("add", None, 11, "B"),
        DiffLine("ctx", 12, 12, "c"),
    )
    assert second.lines == (DiffLine("ctx", 40, 40, "x"), DiffLine("add", None, 41, "y"))
    assert hunks("") == ()
    assert hunks("Binary files differ") == ()


def draft(**over: object) -> DraftComment:
    args: dict[str, object] = {
        "request_id": "review_request_1",
        "file": "webhooks/signing.py",
        "line": 11,
        "side": "new",
        "body": "  Could we use hmac.compare_digest here?  ",
        "head_sha": "a1",
        "at": AT,
    }
    return DraftComment.write(**{**args, **over})  # type: ignore[arg-type]


def test_rev_fr_04_a_draft_comment_and_its_rules() -> None:
    d = draft()
    assert d.body == "Could we use hmac.compare_digest here?"
    assert len(d.pending_events) == 1
    d.pull_events()
    d.edit("Could we use hmac.compare_digest here?", at=AT)
    assert not d.pending_events  # same text: nothing to save
    d.edit("Use compare_digest", at=AT + timedelta(minutes=1))
    assert (d.body, d.updated_at) == ("Use compare_digest", AT + timedelta(minutes=1))
    assert draft(line=None).line is None  # a file comment
    for bad in ({"body": "  "}, {"body": "x" * (MAX_BODY + 1)}, {"side": "left"},
                {"line": 0}, {"file": ""}):  # fmt: skip
        with pytest.raises(InvalidValue):
            draft(**bad)


def finished_review() -> AiReview:
    r = AiReview.start(
        request_id="review_request_1",
        run_id="run-1",
        head_sha="a1",
        checkout=False,
        checkout_note=None,
        diff={"f.py": diff_lines("@@ -1 +1 @@\n+x")},
        at=AT,
    )
    finding = {
        "file": "f.py", "line": 1, "side": "new", "severity": "minor", "category": "bug",
        "message": "m", "suggested_comment": "s",
    }  # fmt: skip
    r.finish(
        {"summary": "s", "risk": {"level": "low", "reason": "r"}, "findings": [finding, finding]},
        cost_usd=0.1,
        at=AT,
    )
    return r


def test_finding_outcomes_accept_dismiss_reopen() -> None:
    r = finished_review()
    r.accept("f1", "draft_comment_1", at=AT)
    r.dismiss("f2", at=AT)
    assert r.outcomes["f1"].draft_id == "draft_comment_1"
    assert r.open_findings() == ()
    with pytest.raises(InvariantViolation):
        r.dismiss("f1", at=AT)
    with pytest.raises(InvariantViolation):
        r.accept("f9", "d", at=AT)
    r.reopen("f2", at=AT)
    assert [f.id for f in r.open_findings()] == ["f2"]
    running = AiReview.start(
        request_id="x", run_id="r2", head_sha="a", checkout=False, checkout_note=None,
        diff={}, at=AT,
    )  # fmt: skip
    assert running.state is AiState.RUNNING
    with pytest.raises(InvariantViolation):
        running.dismiss("f1", at=AT)


def test_status_follows_the_drafts() -> None:
    facts = PrFacts(
        url="u", title="t", author="a", author_is_bot=False, draft=False, labels=(),
        additions=1, deletions=1, changed_files=1, head_sha="a1", head_branch="b",
        ci=Ci.NONE, stacked=0, to_me=True, teams=(),
    )  # fmt: skip
    request = ReviewRequest.found(PrRef("o", "r", 1), facts, requested_at=AT, at=AT)
    request.drafts_changed(2, at=AT)
    assert request.status == "in_progress"
    request.drafts_changed(0, at=AT)
    assert request.status == "pending"
    request.status = "approved"  # posted (S5.5): drafts no longer move it
    request.drafts_changed(1, at=AT)
    assert request.status == "approved"
