"""S5.3 domain: diff lines and the AI review (REV-FR-03)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from work_assistant.modules.reviews.domain.ai_review import (
    AiReview,
    AiReviewFinished,
    AiReviewStarted,
    AiState,
)
from work_assistant.modules.reviews.domain.diff import DiffLines, diff_lines
from work_assistant.shared_kernel.domain.errors import InvariantViolation

AT = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
PATCH = """@@ -10,4 +10,5 @@ def verify(sig):
     header = request.headers[\"X-Sig\"]
-    if header == expected:
+    if hmac.compare_digest(header, expected):
+        log.info(\"ok\")
         return True
     return False
\\ No newline at end of file
@@ -40,2 +41,2 @@
-MAX = 200
+MAX = 300
 END = 1"""


def test_diff_lines_take_hunks_on_both_sides() -> None:
    lines = diff_lines(PATCH)
    assert lines.new == ((10, 14), (41, 42))
    assert lines.old == ((10, 13), (40, 41))
    assert lines.has("new", 12)
    assert lines.has("old", 11)
    assert not lines.has("new", 20)
    assert diff_lines("") == DiffLines()


def review() -> AiReview:
    return AiReview.start(
        request_id="review_request_1",
        run_id="run_1",
        head_sha="a1",
        checkout=True,
        checkout_note=None,
        diff={"webhooks/signing.py": diff_lines(PATCH)},
        at=AT,
    )


def finding(**over: Any) -> dict[str, Any]:
    return {
        "file": "webhooks/signing.py",
        "line": 11,
        "side": "new",
        "severity": "major",
        "category": "security",
        "message": "== on secrets leaks timing",
        "suggested_comment": "Could we use hmac.compare_digest here?",
        **over,
    }


def output(*findings: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": "Verifies both signature headers.",
        "risk": {"level": "medium", "reason": "Touches request auth."},
        "findings": list(findings),
    }


def test_rev_fr_03_a_finished_review_keeps_findings_and_file_notes() -> None:
    r = review()
    assert r.running
    assert isinstance(r.pending_events[0], AiReviewStarted)

    r.finish(
        output(finding(), finding(line=99, severity="nit", category="style")), cost_usd=0.84, at=AT
    )

    assert r.state is AiState.DONE
    assert (r.summary, r.risk, r.risk_reason, r.cost_usd) == (
        "Verifies both signature headers.",
        "medium",
        "Touches request auth.",
        0.84,
    )
    assert [(f.id, f.on_diff) for f in r.findings] == [("f1", True), ("f2", False)]
    assert isinstance(r.pending_events[-1], AiReviewFinished)
    assert r.stale("a2")
    assert not r.stale("a1")
    with pytest.raises(InvariantViolation):
        r.cancel(cost_usd=None, at=AT)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {"summary": "x", "risk": {"level": "huge", "reason": "x"}, "findings": []},
        output(finding(line=0)),
        output(finding(severity="critical")),
        output(finding(message="")),
        {"summary": "x", "risk": {"level": "low", "reason": "x"}, "findings": "none"},
    ],
)
def test_malformed_output_fails_the_review_with_the_reason(bad: object) -> None:
    r = review()
    r.finish(bad, cost_usd=0.5, at=AT)
    assert r.state is AiState.FAILED
    assert r.error is not None
    assert r.error.startswith("the review came back malformed")
    assert r.cost_usd == 0.5


def test_at_most_30_findings_are_kept() -> None:
    r = review()
    r.finish(output(*[finding() for _ in range(40)]), cost_usd=1.0, at=AT)
    assert len(r.findings) == 30


def test_fail_and_cancel() -> None:
    failed = review()
    failed.fail("the run hit its $2 limit", cost_usd=2.0, at=AT)
    assert (failed.state, failed.error) == (AiState.FAILED, "the run hit its $2 limit")
    cancelled = review()
    cancelled.cancel(cost_usd=0.1, at=AT)
    assert cancelled.state is AiState.CANCELLED
