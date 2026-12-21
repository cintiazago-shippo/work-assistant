"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from work_assistant.modules.reviews.domain.ai_review import AiReview
from work_assistant.modules.reviews.domain.draft import DraftComment, DraftCommentId
from work_assistant.modules.reviews.domain.review_request import (
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequestId,
)
from work_assistant.shared_kernel.application.ports import UnitOfWork


class ReviewRequestRepository(Protocol):
    async def add(self, item: ReviewRequest) -> None: ...

    async def save(self, item: ReviewRequest) -> None:
        """Writes it if it has pending events; raises ``ConcurrencyConflict``."""
        ...

    async def get(self, item_id: ReviewRequestId) -> ReviewRequest:
        """Raises ``NotFound``."""
        ...

    async def by_prs(self, prs: list[PrRef]) -> dict[PrRef, ReviewRequest]: ...

    async def active(self) -> list[ReviewRequest]: ...


class AiReviewRepository(Protocol):
    async def add(self, review: AiReview) -> None: ...

    async def save(self, review: AiReview) -> None:
        """Writes it if it has pending events; raises ``ConcurrencyConflict``."""
        ...

    async def latest(self, request_id: str) -> AiReview | None: ...

    async def latest_for(self, request_ids: list[str]) -> dict[str, AiReview]: ...

    async def by_run(self, run_id: str) -> AiReview | None: ...


class DraftRepository(Protocol):
    async def add(self, draft: DraftComment) -> None: ...

    async def save(self, draft: DraftComment) -> None: ...

    async def remove(self, draft: DraftComment) -> None: ...

    async def get(self, request_id: str, draft_id: DraftCommentId) -> DraftComment:
        """Raises ``NotFound`` (also when it belongs to another request)."""
        ...

    async def for_request(self, request_id: str) -> list[DraftComment]:
        """By file, then line (file comments first), then when written."""
        ...

    async def counts(self, request_ids: list[str]) -> dict[str, int]: ...


class ReviewsUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def reviews(self) -> ReviewRequestRepository: ...

    @property
    def ai_reviews(self) -> AiReviewRepository: ...

    @property
    def drafts(self) -> DraftRepository: ...


@dataclass(frozen=True, slots=True)
class FoundPr:
    pr: PrRef
    facts: PrFacts
    #: When a review was last requested from me or my team (the PR's creation if unknown).
    requested_at: datetime


class SourceUnavailable(Exception):
    """GitHub isn't connected or is rate limiting (``reset_at``)."""

    def __init__(self, message: str, reset_at: datetime | None = None) -> None:
        super().__init__(message)
        self.reset_at = reset_at


@dataclass(frozen=True, slots=True)
class ReviewFile:
    path: str
    status: str
    additions: int
    deletions: int
    #: None for binary files or ones GitHub doesn't diff.
    patch: str | None


@dataclass(frozen=True, slots=True)
class PrForReview:
    """What the AI review reads (S5.3)."""

    title: str
    author: str
    url: str
    body: str
    base: str
    head: str
    head_sha: str
    labels: tuple[str, ...]
    files: tuple[ReviewFile, ...]


class ReviewSource(Protocol):
    """Open PRs waiting on my review in my orgs, read with my ``gh`` login (GET only)."""

    async def waiting_on_me(self) -> list[PrRef]:
        """Raises ``SourceUnavailable``."""
        ...

    async def details(self, pr: PrRef) -> FoundPr | None:
        """None if the PR can't be read any more. Raises ``SourceUnavailable``."""
        ...

    async def for_review(self, pr: PrRef) -> PrForReview:
        """Its description and changed files with their patches. Raises
        ``SourceUnavailable`` or ``NotFound``."""
        ...

    async def login(self) -> str:
        """Who gh is logged in as (who a review is posted as). Raises ``SourceUnavailable``."""
        ...


@dataclass(frozen=True, slots=True)
class LineComment:
    file: str
    line: int
    side: str
    body: str


class ReviewPostFailed(Exception):
    """GitHub refused or couldn't be reached; the message says why."""


class ReviewWriter(Protocol):
    """Posts my review on GitHub (S5.5, SEC-NFR-16): only from *Post review* in the preview."""

    async def submit(
        self, pr: PrRef, *, commit_id: str, event: str, body: str, comments: list[LineComment]
    ) -> str:
        """The review's URL. Raises ``ReviewPostFailed``."""
        ...

    async def file_comment(self, pr: PrRef, *, commit_id: str, file: str, body: str) -> None:
        """Raises ``ReviewPostFailed``."""
        ...


@dataclass(frozen=True, slots=True)
class Checkout:
    """Where the reviewer reads the code: a local clone and the PR head commit fetched into
    it, or nothing and why (M5-D3)."""

    repo_path: str | None = None
    commit: str | None = None
    note: str | None = None


class LocalCheckouts(Protocol):
    async def fetch(self, pr: PrRef) -> Checkout:
        """Finds the clone under ``WA_REPOS_ROOT`` and fetches ``pull/<n>/head`` into it."""
        ...


@dataclass(frozen=True, slots=True)
class ContextFile:
    name: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class RunResult:
    status: str
    reason: str | None
    output: object
    cost_usd: float


class ReviewAgent(Protocol):
    """The ``pr-reviewer`` profile, through the agents platform's facades."""

    async def start(
        self,
        *,
        request_id: str,
        title: str,
        instructions: str,
        checkout: Checkout,
        files: list[ContextFile],
    ) -> str:
        """The run's id. Raises ``InvariantViolation`` when agents are off."""
        ...

    async def result(self, run_id: str) -> RunResult: ...

    async def cancel(self, run_id: str) -> None: ...
