"""HTTP adapter for the review queue (S5.1). Translates requests to use cases; no rules here."""

from dataclasses import fields
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import AwareDatetime, BaseModel, Field

from work_assistant.modules.reviews.application.ai_review import AiReviewHandler, AiReviewView
from work_assistant.modules.reviews.application.submission import (
    Post,
    PostedView,
    PreviewView,
    Submission,
    SubmissionHandler,
)
from work_assistant.modules.reviews.application.use_cases import (
    ActionsHandler,
    GetQueueHandler,
    Move,
    QueueView,
    RefreshHandler,
    ReviewItemView,
    Snooze,
)
from work_assistant.modules.reviews.application.workspace import (
    DiffView,
    DraftView,
    NewDraft,
    WorkspaceHandler,
)


class ReasonResponse(BaseModel):
    label: str
    points: int


class SnoozeResponse(BaseModel):
    until: datetime | None
    until_new_commits: bool


class AiSummaryResponse(BaseModel):
    id: str
    state: str
    run_id: str
    findings: int
    risk: str | None
    cost_usd: float | None
    model: str
    stale: bool
    error: str | None
    open_findings: int


class FindingResponse(BaseModel):
    id: str
    file: str
    line: int
    side: str
    severity: str
    category: str
    message: str
    suggested_comment: str
    on_diff: bool
    outcome: str | None
    draft_id: str | None


class AiReviewResponse(BaseModel):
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
    findings: list[FindingResponse]
    cost_usd: float | None
    model: str
    started_at: datetime
    finished_at: datetime | None
    error: str | None

    @staticmethod
    def of(v: AiReviewView) -> "AiReviewResponse":
        return AiReviewResponse(
            **{
                **{f.name: getattr(v, f.name) for f in fields(v)},
                "findings": [
                    FindingResponse(**{x.name: getattr(f, x.name) for x in fields(f)})
                    for f in v.findings
                ],
            }
        )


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
    ai: AiSummaryResponse | None
    drafts: int

    @staticmethod
    def of(v: ReviewItemView) -> "ReviewItemResponse":
        return ReviewItemResponse(
            **{
                **{f.name: getattr(v, f.name) for f in fields(v)},
                "teams": list(v.teams),
                "labels": list(v.labels),
                "reasons": [ReasonResponse(label=r.label, points=r.points) for r in v.reasons],
                "ai": (
                    AiSummaryResponse(**{f.name: getattr(v.ai, f.name) for f in fields(v.ai)})
                    if v.ai
                    else None
                ),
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


class LineResponse(BaseModel):
    kind: str
    old: int | None
    new: int | None
    text: str


class HunkResponse(BaseModel):
    header: str
    lines: list[LineResponse]


class FileResponse(BaseModel):
    path: str
    status: str
    additions: int
    deletions: int
    shown_to_ai: bool
    binary: bool
    hunks: list[HunkResponse]


class DiffResponse(BaseModel):
    head_sha: str
    title: str
    body: str
    base: str
    head: str
    files: list[FileResponse]

    @staticmethod
    def of(v: DiffView) -> "DiffResponse":
        return DiffResponse(
            head_sha=v.head_sha,
            title=v.title,
            body=v.body,
            base=v.base,
            head=v.head,
            files=[
                FileResponse(
                    path=f.path,
                    status=f.status,
                    additions=f.additions,
                    deletions=f.deletions,
                    shown_to_ai=f.shown_to_ai,
                    binary=f.binary,
                    hunks=[
                        HunkResponse(
                            header=h.header,
                            lines=[
                                LineResponse(kind=x.kind, old=x.old, new=x.new, text=x.text)
                                for x in h.lines
                            ],
                        )
                        for h in f.hunks
                    ],
                )
                for f in v.files
            ],
        )


class DraftResponse(BaseModel):
    id: str
    file: str
    line: int | None
    side: str
    body: str
    finding_id: str | None
    head_sha: str
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def of(v: DraftView) -> "DraftResponse":
        return DraftResponse(**{f.name: getattr(v, f.name) for f in fields(v)})


class DraftsResponse(BaseModel):
    items: list[DraftResponse]


class AcceptedResponse(BaseModel):
    draft: DraftResponse
    review: AiReviewResponse


class NewDraftRequest(BaseModel):
    """On a line (``line`` and ``side``: new for added or unchanged lines, old for removed),
    or on the file (``line`` null)."""

    file: str = Field(min_length=1, max_length=1000)
    line: int | None = Field(default=None, ge=1)
    side: Literal["new", "old"] = "new"
    body: str = Field(min_length=1, max_length=10_000)
    #: The line's text as shown (S5.5 flags the comment if it changes).
    line_text: str | None = Field(default=None, max_length=10_000)


class EditDraftRequest(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)


ReviewEvent = Literal["COMMENT", "APPROVE", "REQUEST_CHANGES"]


class SubmissionRequest(BaseModel):
    event: ReviewEvent
    body: str = Field(default="", max_length=10_000)
    #: The draft comments I ticked; the others stay drafts.
    draft_ids: list[str] = Field(default_factory=list, max_length=500)


class PostRequest(SubmissionRequest):
    head_sha: str = Field(min_length=1, max_length=64, description="The preview's head commit")
    checked_ids: list[str] = Field(
        default_factory=list, max_length=500, description="Flagged comments I checked"
    )


class PreviewCommentResponse(BaseModel):
    draft_id: str
    file: str
    line: int | None
    side: str
    body: str
    flagged: bool
    reason: str | None


class PreviewResponse(BaseModel):
    login: str
    head_sha: str
    event: str
    body: str
    comments: list[PreviewCommentResponse]
    kept: int

    @classmethod
    def of(cls, v: PreviewView) -> "PreviewResponse":
        return cls(
            login=v.login,
            head_sha=v.head_sha,
            event=v.event,
            body=v.body,
            comments=[
                PreviewCommentResponse(**{f.name: getattr(c, f.name) for f in fields(c)})
                for c in v.comments
            ],
            kept=v.kept,
        )


class PostedResponse(BaseModel):
    url: str
    posted: int
    kept: int
    failed: list[str]

    @classmethod
    def of(cls, v: PostedView) -> "PostedResponse":
        return cls(url=v.url, posted=v.posted, kept=v.kept, failed=list(v.failed))


def build_router(
    *,
    queue: GetQueueHandler,
    refresh: RefreshHandler,
    actions: ActionsHandler,
    ai: AiReviewHandler,
    workspace: WorkspaceHandler,
    submission: SubmissionHandler,
) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/{item_id}/submission:preview",
        response_model=PreviewResponse,
        operation_id="previewReview",
    )
    async def post_preview(item_id: str, body: SubmissionRequest) -> PreviewResponse:
        """Exactly what *Post review* would post, with comments on changed lines flagged.
        Posts nothing."""
        cmd = Submission(item_id, body.event, body.body, body.draft_ids)
        return PreviewResponse.of(await submission.preview(cmd))

    @router.post("/{item_id}/submission", response_model=PostedResponse, operation_id="postReview")
    async def post_submission(item_id: str, body: PostRequest) -> PostedResponse:
        """Post my review on GitHub (REV-FR-05, SEC-NFR-16): only from the preview's *Post
        review* click, with its head commit and the flagged comments I checked."""
        cmd = Post(item_id, body.event, body.body, body.draft_ids, body.head_sha, body.checked_ids)
        return PostedResponse.of(await submission.post(cmd))

    @router.get("/{item_id}/diff", response_model=DiffResponse, operation_id="getReviewDiff")
    async def get_diff(item_id: str) -> DiffResponse:
        """The PR's description and diff at its head now, parsed into hunks (S5.4)."""
        return DiffResponse.of(await workspace.diff(item_id))

    @router.get("/{item_id}/drafts", response_model=DraftsResponse, operation_id="listDrafts")
    async def get_drafts(item_id: str) -> DraftsResponse:
        drafts = await workspace.drafts(item_id)
        return DraftsResponse(items=[DraftResponse.of(d) for d in drafts.items])

    @router.post(
        "/{item_id}/drafts",
        response_model=DraftResponse,
        status_code=201,
        operation_id="writeDraft",
    )
    async def post_draft(item_id: str, body: NewDraftRequest) -> DraftResponse:
        """A comment I'm writing; nothing is posted (S5.5 posts on my click)."""
        cmd = NewDraft(item_id, body.file, body.line, body.side, body.body, body.line_text)
        return DraftResponse.of(await workspace.write(cmd))

    @router.patch(
        "/{item_id}/drafts/{draft_id}", response_model=DraftResponse, operation_id="editDraft"
    )
    async def patch_draft(item_id: str, draft_id: str, body: EditDraftRequest) -> DraftResponse:
        return DraftResponse.of(await workspace.edit(item_id, draft_id, body.body))

    @router.delete("/{item_id}/drafts/{draft_id}", status_code=204, operation_id="discardDraft")
    async def delete_draft(item_id: str, draft_id: str) -> Response:
        await workspace.discard(item_id, draft_id)
        return Response(status_code=204)

    @router.post(
        "/{item_id}/ai-review/findings/{finding_id}:accept",
        response_model=AcceptedResponse,
        operation_id="acceptFinding",
    )
    async def post_accept(item_id: str, finding_id: str) -> AcceptedResponse:
        """The finding's suggested comment becomes a draft I can edit."""
        accepted = await workspace.accept(item_id, finding_id)
        return AcceptedResponse(
            draft=DraftResponse.of(accepted.draft), review=AiReviewResponse.of(accepted.review)
        )

    @router.post(
        "/{item_id}/ai-review/findings/{finding_id}:dismiss",
        response_model=AiReviewResponse,
        operation_id="dismissFinding",
    )
    async def post_dismiss(item_id: str, finding_id: str) -> AiReviewResponse:
        return AiReviewResponse.of(await workspace.dismiss(item_id, finding_id))

    @router.post(
        "/{item_id}/ai-review/findings/{finding_id}:reopen",
        response_model=AiReviewResponse,
        operation_id="reopenFinding",
    )
    async def post_reopen(item_id: str, finding_id: str) -> AiReviewResponse:
        """Undo accept or dismiss (an accepted finding's draft goes with it)."""
        return AiReviewResponse.of(await workspace.reopen(item_id, finding_id))

    @router.post(
        "/{item_id}/ai-review",
        response_model=AiReviewResponse,
        status_code=201,
        operation_id="startAiReview",
    )
    async def post_ai_review(item_id: str) -> AiReviewResponse:
        """Start the pr-reviewer on this PR (REV-FR-03; only when I click, M5-D2)."""
        return AiReviewResponse.of(await ai.start(item_id))

    @router.get("/{item_id}/ai-review", response_model=AiReviewResponse, operation_id="getAiReview")
    async def get_ai_review(item_id: str) -> AiReviewResponse:
        """The latest AI review of this PR, with its findings."""
        return AiReviewResponse.of(await ai.latest(item_id))

    @router.post(
        "/{item_id}/ai-review:cancel",
        response_model=AiReviewResponse,
        operation_id="cancelAiReview",
    )
    async def post_cancel_ai_review(item_id: str) -> AiReviewResponse:
        return AiReviewResponse.of(await ai.cancel(item_id))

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
