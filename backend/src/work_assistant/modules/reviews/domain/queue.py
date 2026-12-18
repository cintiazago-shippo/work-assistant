"""The queue's order (REV-FR-02, S5.1 plan §2). Pure: no I/O.

Snoozed ones are set aside; drafts are listed after the others; within each list a manual
``order_key`` wins over the score, ties go to the longest wait.
"""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from work_assistant.modules.reviews.domain.review_request import ReviewRequest
from work_assistant.modules.reviews.domain.score import Score, score


@dataclass(frozen=True, slots=True)
class QueueItem:
    request: ReviewRequest
    score: Score

    @property
    def key(self) -> float:
        """Where it sorts: the manual key if I moved it, else the score."""
        if self.request.order_key is not None:
            return self.request.order_key
        return float(self.score.total)


@dataclass(frozen=True, slots=True)
class Queue:
    items: tuple[QueueItem, ...]
    drafts: tuple[QueueItem, ...]
    snoozed: tuple[QueueItem, ...]


def order(requests: list[ReviewRequest], now: datetime, tz: ZoneInfo) -> Queue:
    scored = [QueueItem(r, score(r, now, tz)) for r in requests if r.active]

    def sort(items: list[QueueItem]) -> tuple[QueueItem, ...]:
        return tuple(sorted(items, key=lambda i: (-i.key, -i.score.waiting_hours)))

    awake = [i for i in scored if not i.request.is_snoozed(now)]
    return Queue(
        items=sort([i for i in awake if not i.request.facts.draft]),
        drafts=sort([i for i in awake if i.request.facts.draft]),
        snoozed=sort([i for i in scored if i.request.is_snoozed(now)]),
    )


def key_between(above: float | None, below: float | None) -> float:
    """A key that sorts between two neighbours (None: no neighbour on that side)."""
    if above is not None and below is not None:
        return (above + below) / 2
    if below is not None:
        return below + 1
    if above is not None:
        return above - 1
    return 0.0
