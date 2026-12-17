"""A PR by someone else that I reviewed (F8 ReviewDone, M3.5-D11). Pure Python."""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

REVIEW_STATES = ("APPROVED", "CHANGES_REQUESTED", "COMMENTED")


class ReviewDoneId(EntityId):
    prefix = "review"


@dataclass(frozen=True, kw_only=True)
class ReviewRecorded(DomainEvent):
    """My review of someone's PR was imported or changed (not an activity entry)."""

    event_type: ClassVar[str] = "Impact.ReviewRecorded"
    external_id: str


@dataclass(frozen=True, slots=True)
class MyReviewing:
    """What I did on that PR."""

    states: tuple[str, ...]  # distinct, in order: APPROVED | CHANGES_REQUESTED | COMMENTED
    comments: int
    first_review_at: datetime


class ReviewDone(AggregateRoot[ReviewDoneId]):
    """Refreshed while the PR is open; frozen once it's merged or closed."""

    def __init__(
        self,
        id: ReviewDoneId,  # noqa: A002
        *,
        external_id: str,
        url: str,
        title: str,
        repo: str,
        author: str,
        opened_at: datetime,
        mine: MyReviewing,
        pr_state: str,
        pr_merged_at: datetime | None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.external_id = external_id
        self.url = url
        self.title = title
        self.repo = repo
        self.author = author
        self.opened_at = opened_at
        self.mine = mine
        self.pr_state = pr_state
        self.pr_merged_at = pr_merged_at

    @property
    def frozen(self) -> bool:
        return self.pr_state in ("merged", "closed")

    @property
    def first_response_s(self) -> int:
        """From the PR's opening to my first review."""
        return max(0, int((self.mine.first_review_at - self.opened_at).total_seconds()))

    @classmethod
    def record(
        cls,
        *,
        external_id: str,
        url: str,
        title: str,
        repo: str,
        author: str,
        opened_at: datetime,
        mine: MyReviewing,
        pr_state: str,
        pr_merged_at: datetime | None,
        at: datetime,
    ) -> "ReviewDone":
        _check(mine)
        item = cls(
            ReviewDoneId.new(),
            external_id=external_id,
            url=url,
            title=" ".join(title.split())[:300] or external_id,
            repo=repo,
            author=author,
            opened_at=opened_at,
            mine=mine,
            pr_state=pr_state,
            pr_merged_at=pr_merged_at,
        )
        item._record(
            ReviewRecorded(aggregate_id=str(item.id), occurred_at=at, external_id=external_id)
        )
        return item

    def refresh(
        self, mine: MyReviewing, pr_state: str, pr_merged_at: datetime | None, at: datetime
    ) -> None:
        """New reviews of mine while the PR was open. Nothing changes once frozen."""
        if self.frozen:
            return
        _check(mine)
        if (mine, pr_state, pr_merged_at) == (self.mine, self.pr_state, self.pr_merged_at):
            return
        self.mine, self.pr_state, self.pr_merged_at = mine, pr_state, pr_merged_at
        self._record(
            ReviewRecorded(aggregate_id=str(self.id), occurred_at=at, external_id=self.external_id)
        )


def _check(mine: MyReviewing) -> None:
    if not mine.states:
        raise InvalidValue("a review needs at least one of my review states")
    if any(s not in REVIEW_STATES for s in mine.states):
        raise InvalidValue(f"review states are {', '.join(REVIEW_STATES)}")
