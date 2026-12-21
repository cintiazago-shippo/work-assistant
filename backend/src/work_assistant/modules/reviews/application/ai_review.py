"""The AI pre-review of a PR (S5.3, REV-FR-03): start, settle when its run ends, cancel, read."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import structlog

from work_assistant.modules.reviews.application.ports import (
    ContextFile,
    LocalCheckouts,
    PrForReview,
    ReviewAgent,
    ReviewSource,
    ReviewsUnitOfWork,
    SourceUnavailable,
)
from work_assistant.modules.reviews.domain.ai_review import AiReview, Finding, Outcome
from work_assistant.modules.reviews.domain.diff import DiffLines, diff_lines
from work_assistant.modules.reviews.domain.review_request import ReviewRequest, ReviewRequestId
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvariantViolation,
    NotFound,
)

log = structlog.get_logger(__name__)

#: A file with more changed lines than this isn't shown to the reviewer (usually generated).
MAX_FILE_LINES = 2000
PAUSED_REASON = "paused because the daily agent budget is spent"


# --- views ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AiSummaryView:
    """What the queue shows of the latest AI review."""

    id: str
    state: str
    run_id: str
    findings: int
    risk: str | None
    cost_usd: float | None
    model: str
    stale: bool
    error: str | None
    #: Findings I haven't accepted or dismissed yet (S5.4).
    open_findings: int = 0


@dataclass(frozen=True, slots=True)
class FindingView:
    id: str
    file: str
    line: int
    side: str
    severity: str
    category: str
    message: str
    suggested_comment: str
    on_diff: bool
    #: What I did with it (S5.4): accepted, dismissed, or None while open.
    outcome: str | None = None
    draft_id: str | None = None


@dataclass(frozen=True, slots=True)
class AiReviewView:
    id: str
    request_id: str
    run_id: str
    state: str
    head_sha: str
    stale: bool
    checkout: bool
    checkout_note: str | None
    summary: str | None
    risk: str | None
    risk_reason: str | None
    findings: tuple[FindingView, ...]
    cost_usd: float | None
    model: str
    started_at: datetime
    finished_at: datetime | None
    error: str | None


def summary_view(review: AiReview, head_sha: str) -> AiSummaryView:
    return AiSummaryView(
        id=str(review.id),
        state=review.state.value,
        run_id=review.run_id,
        findings=len(review.findings),
        risk=review.risk,
        cost_usd=review.cost_usd,
        model=review.model,
        stale=review.stale(head_sha),
        error=review.error,
        open_findings=len(review.open_findings()),
    )


def _finding(f: Finding, outcome: Outcome | None) -> FindingView:
    return FindingView(
        f.id,
        f.file,
        f.line,
        f.side,
        f.severity,
        f.category,
        f.message,
        f.suggested_comment,
        f.on_diff,
        outcome.state if outcome else None,
        outcome.draft_id if outcome else None,
    )


def review_view(review: AiReview, head_sha: str) -> AiReviewView:
    return AiReviewView(
        id=str(review.id),
        request_id=review.request_id,
        run_id=review.run_id,
        state=review.state.value,
        head_sha=review.head_sha,
        stale=review.stale(head_sha),
        checkout=review.checkout,
        checkout_note=review.checkout_note,
        summary=review.summary,
        risk=review.risk,
        risk_reason=review.risk_reason,
        findings=tuple(_finding(f, review.outcomes.get(f.id)) for f in review.findings),
        cost_usd=review.cost_usd,
        model=review.model,
        started_at=review.started_at,
        finished_at=review.finished_at,
        error=review.error,
    )


# --- what the reviewer reads ------------------------------------------------------------


def pr_markdown(request: ReviewRequest, pr: PrForReview, skipped: list[str]) -> str:
    labels = ", ".join(pr.labels) or "none"
    lines = [
        f"# {pr.title}",
        "",
        f"- Pull request: {request.pr} ({pr.url})",
        f"- Author: {pr.author}",
        f"- Branch: {pr.head} into {pr.base}",
        f"- Head commit: {pr.head_sha}",
        f"- Labels: {labels}",
        f"- Files changed: {len(pr.files)}",
        "",
        "## Description",
        "",
        pr.body.strip() or "(no description)",
    ]
    if skipped:
        lines += ["", "## Not shown in diff.patch", ""]
        lines += [f"- {s}" for s in skipped]
    return "\n".join(lines) + "\n"


def diff_text(pr: PrForReview) -> tuple[str, list[str]]:
    """The patches the reviewer reads, and the files left out (with why)."""
    parts: list[str] = []
    skipped: list[str] = []
    for f in pr.files:
        if f.patch is None:
            skipped.append(f"{f.path} ({f.status}; binary or not diffed by GitHub)")
        elif f.additions + f.deletions > MAX_FILE_LINES:
            skipped.append(f"{f.path} (+{f.additions} / -{f.deletions}: too large to show)")
        else:
            parts.append(f"diff --git a/{f.path} b/{f.path}\n--- a/{f.path}\n+++ b/{f.path}\n")
            parts.append(f.patch.rstrip("\n") + "\n")
    return "".join(parts), skipped


def anchors(pr: PrForReview) -> dict[str, DiffLines]:
    return {f.path: diff_lines(f.patch) for f in pr.files if f.patch}


# --- use cases --------------------------------------------------------------------------


class AiReviewHandler:
    """Start, cancel and read the AI review of a review request; settle it when its run
    ends (``Agents.RunFinished``, or a check right after starting)."""

    def __init__(
        self,
        uow: Callable[[], ReviewsUnitOfWork],
        source: ReviewSource,
        checkouts: LocalCheckouts,
        agent: ReviewAgent,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._source = source
        self._checkouts = checkouts
        self._agent = agent
        self._clock = clock

    async def start(self, request_id: str) -> AiReviewView:
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            latest = await uow.ai_reviews.latest(str(request.id))
        if not request.active:
            raise InvariantViolation("this PR is no longer waiting on your review")
        if latest is not None and latest.running:
            raise InvariantViolation("an AI review of this PR is already running")
        try:
            pr = await self._source.for_review(request.pr)
        except SourceUnavailable as error:
            raise InvariantViolation(f"can't read the PR from GitHub: {error}") from None
        checkout = await self._checkouts.fetch(request.pr)
        diff, skipped = diff_text(pr)
        run_id = await self._agent.start(
            request_id=str(request.id),
            title=f"Review {request.pr}: {pr.title}"[:200],
            instructions=(
                f"Review pull request {request.pr}: {pr.title}. Read pr.md first, then diff.patch."
            ),
            checkout=checkout,
            files=[
                ContextFile("pr.md", "The pull request", pr_markdown(request, pr, skipped)),
                ContextFile("diff.patch", "Its diff", diff or "(no text changes)\n"),
            ],
        )
        review = AiReview.start(
            request_id=str(request.id),
            run_id=run_id,
            head_sha=pr.head_sha,
            checkout=checkout.repo_path is not None,
            checkout_note=checkout.note,
            diff=anchors(pr),
            at=self._clock.now(),
        )
        async with self._uow() as uow:
            await uow.ai_reviews.add(review)
            await uow.commit()
        await self.settle(run_id)  # a quick run may have ended before we saved it
        return await self.latest(str(request.id))

    async def settle(self, run_id: str) -> None:
        """Keep what a finished run returned (nothing if it's still working)."""
        result = await self._agent.result(run_id)
        if result.status in ("queued", "running", "waiting_approval"):
            return
        if result.status == "paused":
            await self._agent.cancel(run_id)
        now = self._clock.now()
        try:
            async with self._uow() as uow:
                review = await uow.ai_reviews.by_run(run_id)
                if review is None or not review.running:
                    return
                if result.status == "succeeded":
                    review.finish(result.output, cost_usd=result.cost_usd, at=now)
                elif result.status == "cancelled":
                    review.cancel(cost_usd=result.cost_usd, at=now)
                else:
                    reason = PAUSED_REASON if result.status == "paused" else result.reason
                    review.fail(reason or "the review run failed", cost_usd=result.cost_usd, at=now)
                await uow.ai_reviews.save(review)
                await uow.commit()
        except ConcurrencyConflict:
            log.info("reviews.ai_settled_elsewhere", run_id=run_id)

    async def cancel(self, request_id: str) -> AiReviewView:
        async with self._uow() as uow:
            latest = await uow.ai_reviews.latest(request_id)
        if latest is None or not latest.running:
            raise InvariantViolation("no AI review of this PR is running")
        await self._agent.cancel(latest.run_id)
        await self.settle(latest.run_id)
        return await self.latest(request_id)

    async def latest(self, request_id: str) -> AiReviewView:
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            review = await uow.ai_reviews.latest(str(request.id))
        if review is None:
            raise NotFound("no AI review of this PR yet")
        return review_view(review, request.facts.head_sha)
