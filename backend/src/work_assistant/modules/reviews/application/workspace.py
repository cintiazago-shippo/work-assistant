"""The review workspace (S5.4, REV-FR-04): the diff, my draft comments, and what I do with the
AI's findings. Nothing here posts to GitHub (S5.5 does, on my click)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.reviews.application.ai_review import (
    MAX_FILE_LINES,
    AiReviewView,
    review_view,
)
from work_assistant.modules.reviews.application.ports import (
    ReviewSource,
    ReviewsUnitOfWork,
    SourceUnavailable,
)
from work_assistant.modules.reviews.domain.ai_review import AiReview
from work_assistant.modules.reviews.domain.diff import hunks
from work_assistant.modules.reviews.domain.draft import DraftComment, DraftCommentId
from work_assistant.modules.reviews.domain.review_request import ReviewRequest, ReviewRequestId
from work_assistant.modules.reviews.domain.submission import line_texts
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

# --- views ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineView:
    kind: str
    old: int | None
    new: int | None
    text: str


@dataclass(frozen=True, slots=True)
class HunkView:
    header: str
    lines: tuple[LineView, ...]


@dataclass(frozen=True, slots=True)
class FileView:
    path: str
    status: str
    additions: int
    deletions: int
    #: In diff.patch for the AI (not binary, not over the size limit).
    shown_to_ai: bool
    #: No text diff from GitHub (binary or too large).
    binary: bool
    hunks: tuple[HunkView, ...]


@dataclass(frozen=True, slots=True)
class DiffView:
    head_sha: str
    title: str
    body: str
    base: str
    head: str
    files: tuple[FileView, ...]


@dataclass(frozen=True, slots=True)
class DraftView:
    id: str
    file: str
    line: int | None
    side: str
    body: str
    finding_id: str | None
    head_sha: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DraftsView:
    items: tuple[DraftView, ...]


@dataclass(frozen=True, slots=True)
class AcceptedView:
    draft: DraftView
    review: AiReviewView


def draft_view(d: DraftComment) -> DraftView:
    return DraftView(
        str(d.id), d.file, d.line, d.side, d.body, d.finding_id, d.head_sha, d.created_at,
        d.updated_at,
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class NewDraft:
    request_id: str
    file: str
    line: int | None
    side: str
    body: str
    #: The line's text as I saw it (S5.5's moved-line check).
    line_text: str | None = None


class WorkspaceHandler:
    def __init__(
        self, uow: Callable[[], ReviewsUnitOfWork], source: ReviewSource, clock: Clock
    ) -> None:
        self._uow = uow
        self._source = source
        self._clock = clock

    # --- the diff -------------------------------------------------------------------

    async def diff(self, request_id: str) -> DiffView:
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
        try:
            pr = await self._source.for_review(request.pr)
        except SourceUnavailable as error:
            raise InvariantViolation(f"can't read the PR from GitHub: {error}") from None
        return DiffView(
            head_sha=pr.head_sha,
            title=pr.title,
            body=pr.body,
            base=pr.base,
            head=pr.head,
            files=tuple(
                FileView(
                    path=f.path,
                    status=f.status,
                    additions=f.additions,
                    deletions=f.deletions,
                    shown_to_ai=f.patch is not None and f.additions + f.deletions <= MAX_FILE_LINES,
                    binary=f.patch is None,
                    hunks=tuple(
                        HunkView(
                            h.header,
                            tuple(LineView(x.kind, x.old, x.new, x.text) for x in h.lines),
                        )
                        for h in hunks(f.patch or "")
                    ),
                )
                for f in pr.files
            ),
        )

    # --- drafts ---------------------------------------------------------------------

    async def drafts(self, request_id: str) -> DraftsView:
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            items = await uow.drafts.for_request(str(request.id))
        return DraftsView(tuple(draft_view(d) for d in items))

    async def write(self, cmd: NewDraft) -> DraftView:
        now = self._clock.now()
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(cmd.request_id))
            draft = DraftComment.write(
                request_id=str(request.id),
                file=cmd.file,
                line=cmd.line,
                side=cmd.side,
                body=cmd.body,
                head_sha=request.facts.head_sha,
                at=now,
                line_text=cmd.line_text,
            )
            await uow.drafts.add(draft)
            await self._status(uow, request, now)
            await uow.commit()
        return draft_view(draft)

    async def edit(self, request_id: str, draft_id: str, body: str) -> DraftView:
        async with self._uow() as uow:
            draft = await uow.drafts.get(request_id, DraftCommentId.parse(draft_id))
            draft.edit(body, at=self._clock.now())
            await uow.drafts.save(draft)
            await uow.commit()
        return draft_view(draft)

    async def discard(self, request_id: str, draft_id: str) -> None:
        """Gone; a finding it came from is open again."""
        now = self._clock.now()
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            draft = await uow.drafts.get(str(request.id), DraftCommentId.parse(draft_id))
            await uow.drafts.remove(draft)
            review = await uow.ai_reviews.latest(str(request.id))
            if review and draft.finding_id:
                outcome = review.outcomes.get(draft.finding_id)
                if outcome and outcome.draft_id == str(draft.id):
                    review.reopen(draft.finding_id, at=now)
                    await uow.ai_reviews.save(review)
            await self._status(uow, request, now)
            await uow.commit()

    # --- findings -------------------------------------------------------------------

    async def accept(self, request_id: str, finding_id: str) -> AcceptedView:
        """A draft from the finding's suggested comment, on its line (or on its file when the
        line isn't in the diff)."""
        now = self._clock.now()
        line_text = await self._line_text(request_id, finding_id)
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            review = await self._review(uow, request)
            finding = review.finding(finding_id)
            draft = DraftComment.write(
                request_id=str(request.id),
                file=finding.file,
                line=finding.line if finding.on_diff else None,
                side=finding.side,
                body=finding.suggested_comment,
                head_sha=review.head_sha,
                finding_id=finding.id,
                at=now,
                line_text=line_text,
            )
            review.accept(finding.id, str(draft.id), at=now)
            await uow.drafts.add(draft)
            await uow.ai_reviews.save(review)
            await self._status(uow, request, now)
            await uow.commit()
        return AcceptedView(draft_view(draft), review_view(review, request.facts.head_sha))

    async def dismiss(self, request_id: str, finding_id: str) -> AiReviewView:
        now = self._clock.now()
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            review = await self._review(uow, request)
            review.dismiss(finding_id, at=now)
            await uow.ai_reviews.save(review)
            await uow.commit()
        return review_view(review, request.facts.head_sha)

    async def reopen(self, request_id: str, finding_id: str) -> AiReviewView:
        """Undo: an accepted finding's draft is discarded with it."""
        now = self._clock.now()
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            review = await self._review(uow, request)
            outcome = review.outcomes.get(finding_id)
            review.reopen(finding_id, at=now)
            if outcome and outcome.draft_id:
                for draft in await uow.drafts.for_request(str(request.id)):
                    if str(draft.id) == outcome.draft_id:
                        await uow.drafts.remove(draft)
            await uow.ai_reviews.save(review)
            await self._status(uow, request, now)
            await uow.commit()
        return review_view(review, request.facts.head_sha)

    async def _line_text(self, request_id: str, finding_id: str) -> str | None:
        """The finding's line as the diff shows it now, when the review is for the current
        commit; best effort (None if GitHub can't be read: *Post review* then flags it if the
        PR moved)."""
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(request_id))
            review = await self._review(uow, request)
        finding = review.finding(finding_id)
        if not finding.on_diff:
            return None
        try:
            pr = await self._source.for_review(request.pr)
        except (SourceUnavailable, NotFound):
            return None
        if pr.head_sha != review.head_sha:
            return None
        for f in pr.files:
            if f.path == finding.file:
                return line_texts(hunks(f.patch or "")).get((finding.side, finding.line))
        return None

    @staticmethod
    async def _review(uow: ReviewsUnitOfWork, request: ReviewRequest) -> AiReview:
        review = await uow.ai_reviews.latest(str(request.id))
        if review is None:
            raise InvariantViolation("this PR has no AI review")
        return review

    @staticmethod
    async def _status(uow: ReviewsUnitOfWork, request: ReviewRequest, at: datetime) -> None:
        count = len(await uow.drafts.for_request(str(request.id)))
        request.drafts_changed(count, at=at)
        await uow.reviews.save(request)
