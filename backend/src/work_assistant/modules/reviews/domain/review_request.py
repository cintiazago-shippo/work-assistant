"""ReviewRequest aggregate (specs/03 Reviews, F4 REV-FR-01, 02). Pure Python: no I/O.

A PR waiting on my review, sent to me or to one of my teams (M5-D1). The sync (S5.1) keeps
its facts current; a request that is gone keeps its row, inactive, so drafts and the AI
review (S5.3 to S5.5) survive a re-request.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

#: pending → in_progress (drafts, S5.4) → commented | approved | changes_requested (S5.5);
#: dismissed when GitHub dismisses my review.
STATUSES = ("pending", "in_progress", "commented", "approved", "changes_requested", "dismissed")
#: The review events GitHub takes, and the status each leaves (S5.5).
REVIEW_EVENTS = {
    "COMMENT": "commented",
    "APPROVE": "approved",
    "REQUEST_CHANGES": "changes_requested",
}
EVENT_WORDS = {
    "COMMENT": "Commented",
    "APPROVE": "Approved",
    "REQUEST_CHANGES": "Changes requested",
}


class ReviewRequestId(EntityId):
    prefix = "review_request"


class Ci(StrEnum):
    PASSING = "passing"
    FAILING = "failing"
    RUNNING = "running"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class PrRef:
    owner: str
    repo: str
    number: int

    def __str__(self) -> str:
        return f"{self.owner}/{self.repo}#{self.number}"


@dataclass(frozen=True, slots=True, kw_only=True)
class PrFacts:
    """What GitHub says about the PR at the last sync."""

    url: str
    title: str
    author: str
    author_is_bot: bool
    draft: bool
    labels: tuple[str, ...]
    additions: int
    deletions: int
    changed_files: int
    head_sha: str
    head_branch: str
    ci: Ci
    #: Open PRs whose base is this PR's branch.
    stacked: int
    #: Requested from me directly; otherwise only through ``teams``.
    to_me: bool
    #: The teams it was requested through, ``org/slug``.
    teams: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Snooze:
    """Until a time, or (``until`` None) until the head commit is no longer ``head_sha``."""

    until: datetime | None = None
    head_sha: str | None = None


@dataclass(frozen=True, kw_only=True)
class ReviewRequested(DomainEvent):
    """New in my queue, or requested again after it had left."""

    event_type: ClassVar[str] = "Reviews.ReviewRequested"
    pr: str
    title: str


@dataclass(frozen=True, kw_only=True)
class ReviewRequestLeft(DomainEvent):
    """No longer waiting on me: reviewed, request removed, merged or closed."""

    event_type: ClassVar[str] = "Reviews.RequestLeft"
    pr: str


@dataclass(frozen=True, kw_only=True)
class ReviewRequestChanged(DomainEvent):
    """Its facts, snooze or place in the queue changed (refreshes the page live)."""

    event_type: ClassVar[str] = "Reviews.ReviewRequestChanged"
    pr: str


@dataclass(frozen=True, kw_only=True)
class ReviewSubmitted(ActivityEvent):
    """I posted my review on GitHub, from the preview (S5.5, SEC-NFR-16)."""

    event_type: ClassVar[str] = "Reviews.ReviewSubmitted"
    pr: str
    title: str
    url: str
    event: str
    comments: int

    def activity(self) -> ActivityRecord:
        count = f"{self.comments} comment" + ("" if self.comments == 1 else "s")
        return ActivityRecord(
            kind="reviews.review_submitted",
            item=WorkItemRef("reviews", "review_request", self.aggregate_id),
            summary=f"Reviewed {self.pr} · {EVENT_WORDS[self.event]} · {count}",
            metadata={"event": self.event, "comments": self.comments, "url": self.url},
        )


class ReviewRequest(AggregateRoot[ReviewRequestId]):
    def __init__(
        self,
        id: ReviewRequestId,  # noqa: A002
        *,
        pr: PrRef,
        facts: PrFacts,
        requested_at: datetime,
        active: bool,
        status: str,
        snooze: Snooze | None,
        order_key: float | None,
        synced_at: datetime,
        created_at: datetime,
        submitted_at: datetime | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.pr = pr
        self.facts = facts
        self.requested_at = requested_at
        self.active = active
        self.status = status
        self.snooze = snooze
        self.order_key = order_key
        self.synced_at = synced_at
        self.created_at = created_at
        #: When I last posted a review here (S5.5): a request older than that is the one I
        #: answered, so it doesn't bring the PR back.
        self.submitted_at = submitted_at

    @classmethod
    def found(
        cls, pr: PrRef, facts: PrFacts, *, requested_at: datetime, at: datetime
    ) -> "ReviewRequest":
        item = cls(
            ReviewRequestId.new(),
            pr=pr,
            facts=facts,
            requested_at=requested_at,
            active=True,
            status="pending",
            snooze=None,
            order_key=None,
            synced_at=at,
            created_at=at,
        )
        item._record(
            ReviewRequested(
                aggregate_id=str(item.id), occurred_at=at, pr=str(pr), title=facts.title
            )
        )
        return item

    # --- sync --------------------------------------------------------------------------

    def refresh(self, facts: PrFacts, *, requested_at: datetime, at: datetime) -> None:
        """The sync found it waiting on me (again)."""
        self.synced_at = at
        if not self.active:
            if self.submitted_at is not None and requested_at <= self.submitted_at:
                return  # GitHub still lists the request I just answered
            self.active = True
            self.facts = facts
            self.requested_at = requested_at
            if self.status not in ("pending", "in_progress"):
                self.status = "pending"  # asked again after my review
            self._record(
                ReviewRequested(
                    aggregate_id=str(self.id), occurred_at=at, pr=str(self.pr), title=facts.title
                )
            )
            return
        changed = facts != self.facts or requested_at != self.requested_at
        self.facts = facts
        self.requested_at = requested_at
        if self.snooze and self.snooze.until is None and self.snooze.head_sha != facts.head_sha:
            self.snooze = None
            changed = True
        if changed:
            self._changed(at)

    def leave(self, *, at: datetime) -> None:
        if not self.active:
            return
        self.active = False
        self.snooze = None
        self.order_key = None
        self.synced_at = at
        self._record(ReviewRequestLeft(aggregate_id=str(self.id), occurred_at=at, pr=str(self.pr)))

    # --- my actions --------------------------------------------------------------------

    def submitted(self, event: str, *, comments: int, url: str, at: datetime) -> None:
        """My review is on GitHub: the PR leaves the queue at once (S5.5)."""
        if event not in REVIEW_EVENTS:
            raise InvariantViolation(f"unknown review event {event}")
        self.status = REVIEW_EVENTS[event]
        self.submitted_at = at
        self.active = False
        self.snooze = None
        self.order_key = None
        self._record(
            ReviewSubmitted(
                aggregate_id=str(self.id),
                occurred_at=at,
                pr=str(self.pr),
                title=self.facts.title,
                url=url or self.facts.url,
                event=event,
                comments=comments,
            )
        )
        self._record(ReviewRequestLeft(aggregate_id=str(self.id), occurred_at=at, pr=str(self.pr)))

    def snooze_until(self, until: datetime, *, at: datetime) -> None:
        self._require_active("snooze")
        if until <= at:
            raise InvariantViolation("snooze until a time in the future")
        self.snooze = Snooze(until=until)
        self._changed(at)

    def snooze_until_new_commits(self, *, at: datetime) -> None:
        self._require_active("snooze")
        self.snooze = Snooze(head_sha=self.facts.head_sha)
        self._changed(at)

    def unsnooze(self, *, at: datetime) -> None:
        if self.snooze is not None:
            self.snooze = None
            self._changed(at)

    def move(self, order_key: float, *, at: datetime) -> None:
        self._require_active("reorder")
        self.order_key = order_key
        self._changed(at)

    def unmove(self, *, at: datetime) -> None:
        """Back to score order."""
        if self.order_key is not None:
            self.order_key = None
            self._changed(at)

    def drafts_changed(self, count: int, *, at: datetime) -> None:
        """``in_progress`` while I have draft comments, ``pending`` when none are left (S5.4).
        A posted review's status (S5.5) isn't touched."""
        status = "in_progress" if count else "pending"
        if self.status in ("pending", "in_progress") and status != self.status:
            self.status = status
            self._changed(at)

    def is_snoozed(self, now: datetime) -> bool:
        if self.snooze is None:
            return False
        if self.snooze.until is not None:
            return self.snooze.until > now
        return self.snooze.head_sha == self.facts.head_sha

    def _require_active(self, action: str) -> None:
        if not self.active:
            raise InvariantViolation(f"can't {action} a PR that is no longer waiting on me")

    def _changed(self, at: datetime) -> None:
        self._record(
            ReviewRequestChanged(aggregate_id=str(self.id), occurred_at=at, pr=str(self.pr))
        )
