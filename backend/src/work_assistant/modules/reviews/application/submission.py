"""Posting my review (S5.5, REV-FR-05, SEC-NFR-16): the preview, then *Post review*.

Only ``post`` writes to GitHub, and only the drafts the preview showed, on the head commit it
showed, once every flagged comment was checked. Nothing else in the app posts reviews.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from structlog import get_logger

from work_assistant.modules.reviews.application.ports import (
    LineComment,
    PrForReview,
    ReviewPostFailed,
    ReviewSource,
    ReviewsUnitOfWork,
    ReviewWriter,
    SourceUnavailable,
)
from work_assistant.modules.reviews.domain.diff import hunks
from work_assistant.modules.reviews.domain.draft import DraftComment
from work_assistant.modules.reviews.domain.review_request import ReviewRequest, ReviewRequestId
from work_assistant.modules.reviews.domain.submission import (
    FileLines,
    check_review,
    flags,
    line_texts,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Submission:
    request_id: str
    event: str
    body: str
    draft_ids: Sequence[str]


@dataclass(frozen=True, slots=True)
class Post(Submission):
    #: The head commit the preview showed.
    head_sha: str = ""
    #: Flagged comments I checked (*It still fits*).
    checked_ids: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class PreviewComment:
    draft_id: str
    file: str
    line: int | None
    side: str
    body: str
    flagged: bool
    reason: str | None


@dataclass(frozen=True, slots=True)
class PreviewView:
    login: str
    head_sha: str
    event: str
    body: str
    comments: tuple[PreviewComment, ...]
    #: Drafts not ticked: they stay drafts.
    kept: int


@dataclass(frozen=True, slots=True)
class PostedView:
    url: str
    posted: int
    #: Drafts that stay: not ticked, or a file comment GitHub refused after the review.
    kept: int
    #: File comments that didn't go, and why.
    failed: tuple[str, ...]


class SubmissionHandler:
    def __init__(
        self,
        uow: Callable[[], ReviewsUnitOfWork],
        source: ReviewSource,
        writer: ReviewWriter,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._source = source
        self._writer = writer
        self._clock = clock

    async def preview(self, cmd: Submission) -> PreviewView:
        request, ticked, kept = await self._load(cmd)
        body = check_review(cmd.event, cmd.body, len(ticked))
        pr = await self._read(request)
        login = await self._login()
        flagged = {f.draft_id: f.reason for f in flags(ticked, pr.head_sha, _files(pr))}
        return PreviewView(
            login=login,
            head_sha=pr.head_sha,
            event=cmd.event,
            body=body,
            comments=tuple(
                PreviewComment(
                    draft_id=str(d.id),
                    file=d.file,
                    line=d.line,
                    side=d.side,
                    body=d.body,
                    flagged=str(d.id) in flagged,
                    reason=flagged.get(str(d.id)),
                )
                for d in ticked
            ),
            kept=kept,
        )

    async def post(self, cmd: Post) -> PostedView:
        request, ticked, kept = await self._load(cmd)
        body = check_review(cmd.event, cmd.body, len(ticked))
        pr = await self._read(request)
        if pr.head_sha != cmd.head_sha:
            raise InvariantViolation(
                "the PR has new commits since the preview: check the comments again",
                code="HEAD_MOVED",
            )
        unchecked = [
            f for f in flags(ticked, pr.head_sha, _files(pr)) if f.draft_id not in cmd.checked_ids
        ]
        if unchecked:
            raise InvariantViolation(
                f"{len(unchecked)} comment(s) on a changed line need checking first",
                code="UNCHECKED_COMMENTS",
            )
        on_lines = [d for d in ticked if d.line is not None]
        on_files = [d for d in ticked if d.line is None]
        try:
            url = await self._writer.submit(
                request.pr,
                commit_id=pr.head_sha,
                event=cmd.event,
                body=body,
                comments=[LineComment(d.file, d.line or 0, d.side, d.body) for d in on_lines],
            )
        except ReviewPostFailed as error:
            log.info("reviews.post_failed", pr=str(request.pr), error=str(error))
            raise InvariantViolation(
                f"GitHub didn't take the review: {error}", code="POST_FAILED"
            ) from None
        posted: list[DraftComment] = list(on_lines)
        failed: list[str] = []
        for draft in on_files:
            try:
                await self._writer.file_comment(
                    request.pr, commit_id=pr.head_sha, file=draft.file, body=draft.body
                )
                posted.append(draft)
            except ReviewPostFailed as error:
                failed.append(f"{draft.file}: {error}")
        await self._settle(request.id, posted, cmd.event, url)
        return PostedView(url, len(posted), kept + len(failed), tuple(failed))

    # --- helpers --------------------------------------------------------------------

    async def _load(self, cmd: Submission) -> tuple[ReviewRequest, list[DraftComment], int]:
        async with self._uow() as uow:
            request = await uow.reviews.get(ReviewRequestId.parse(cmd.request_id))
            drafts = await uow.drafts.for_request(str(request.id))
        if not request.active:
            raise InvariantViolation("this PR is no longer waiting on your review")
        wanted = set(cmd.draft_ids)
        ticked = [d for d in drafts if str(d.id) in wanted]
        if len(ticked) != len(wanted):
            raise InvalidValue("some ticked comments aren't drafts of this PR any more")
        return request, ticked, len(drafts) - len(ticked)

    async def _read(self, request: ReviewRequest) -> PrForReview:
        try:
            return await self._source.for_review(request.pr)
        except SourceUnavailable as error:
            raise InvariantViolation(f"can't read the PR from GitHub: {error}") from None

    async def _login(self) -> str:
        try:
            return await self._source.login()
        except SourceUnavailable as error:
            raise InvariantViolation(f"can't read who gh is logged in as: {error}") from None

    async def _settle(
        self,
        request_id: ReviewRequestId,
        posted: list[DraftComment],
        event: str,
        url: str,
    ) -> None:
        """The posted drafts go; the PR leaves the queue."""
        now = self._clock.now()
        async with self._uow() as uow:
            request = await uow.reviews.get(request_id)
            for draft in posted:
                await uow.drafts.remove(draft)
            request.submitted(event, comments=len(posted), url=url, at=now)
            await uow.reviews.save(request)
            await uow.commit()


def _files(pr: PrForReview) -> dict[str, FileLines]:
    return {f.path: line_texts(hunks(f.patch or "")) for f in pr.files}
