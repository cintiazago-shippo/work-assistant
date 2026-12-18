"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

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


class ReviewsUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def reviews(self) -> ReviewRequestRepository: ...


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


class ReviewSource(Protocol):
    """Open PRs waiting on my review in my orgs, read with my ``gh`` login (GET only)."""

    async def waiting_on_me(self) -> list[PrRef]:
        """Raises ``SourceUnavailable``."""
        ...

    async def details(self, pr: PrRef) -> FoundPr | None:
        """None if the PR can't be read any more. Raises ``SourceUnavailable``."""
        ...
