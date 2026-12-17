"""The GitHub import's state (F8 IMP-FR-01, IMP-NFR-04, M3.5-D9). Pure Python."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import ClassVar

from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

#: Later runs look back this far before the cursor (late merges, edits to reviews).
OVERLAP = timedelta(days=2)


class ImportRunId(EntityId):
    prefix = "import"


@dataclass(frozen=True, kw_only=True)
class ImportFinished(ActivityEvent):
    event_type: ClassVar[str] = "Impact.ImportFinished"
    prs: int
    reviews: int

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="impact.import_finished",
            item=WorkItemRef("impact", "import", self.aggregate_id),
            summary=(
                f"Impact: imported {_count(self.prs, 'PR')} and {_count(self.reviews, 'review')}"
            ),
            metadata={"prs": self.prs, "reviews": self.reviews},
        )


@dataclass(frozen=True, kw_only=True)
class ImportChecked(DomainEvent):
    """A run that found nothing new: not an activity entry (no daily noise)."""

    event_type: ClassVar[str] = "Impact.ImportChecked"


@dataclass(frozen=True, kw_only=True)
class ImportFailed(DomainEvent):
    event_type: ClassVar[str] = "Impact.ImportFailed"
    error: str


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def months_back(today: date, months: int) -> list[tuple[date, date]]:
    """Calendar months, newest first, the current one included: [(first day, last day)]."""
    found: list[tuple[date, date]] = []
    year, month = today.year, today.month
    for _ in range(months + 1):
        first = date(year, month, 1)
        nxt = date(year + month // 12, month % 12 + 1, 1)
        found.append((first, min(nxt - timedelta(days=1), today)))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return found


class ImportRun(AggregateRoot[ImportRunId]):
    """One row. ``cursor``: the latest merge / review time imported; None until the first
    import finished (then the backfill runs)."""

    def __init__(
        self,
        id: ImportRunId,  # noqa: A002
        *,
        cursor: datetime | None = None,
        last_success_at: datetime | None = None,
        last_error: str | None = None,
        retry_at: datetime | None = None,
        prs: int = 0,
        reviews: int = 0,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.cursor = cursor
        self.last_success_at = last_success_at
        self.last_error = last_error
        self.retry_at = retry_at
        self.prs = prs
        self.reviews = reviews

    @staticmethod
    def new() -> "ImportRun":
        return ImportRun(ImportRunId.new())

    @property
    def backfilled(self) -> bool:
        return self.cursor is not None

    def windows(self, today: date, backfill_months: int) -> list[tuple[date, date]]:
        """What to ask GitHub for, newest first: the backfill month by month the first
        time (M3.5-D9), then from the cursor minus two days."""
        if self.cursor is None:
            return months_back(today, backfill_months)
        start = (self.cursor - OVERLAP).date()
        months = max(0, (today.year - start.year) * 12 + today.month - start.month)
        return [(max(first, start), last) for first, last in months_back(today, months)]

    def finished(self, *, cursor: datetime | None, prs: int, reviews: int, at: datetime) -> None:
        self.cursor = max(filter(None, (self.cursor, cursor)), default=at)
        self.last_success_at, self.last_error, self.retry_at = at, None, None
        self.prs, self.reviews = prs, reviews
        if prs or reviews:
            self._record(
                ImportFinished(aggregate_id=str(self.id), occurred_at=at, prs=prs, reviews=reviews)
            )
        else:
            self._record(ImportChecked(aggregate_id=str(self.id), occurred_at=at))

    def failed(
        self,
        error: str,
        at: datetime,
        *,
        retry_at: datetime | None = None,
        cursor: datetime | None = None,
    ) -> None:
        """Stops; what was imported stays. A partial backfill keeps no cursor, so it starts
        again (known PRs are skipped); a later run keeps the progress it made."""
        if self.cursor is not None and cursor is not None:
            self.cursor = max(self.cursor, cursor)
        self.last_error, self.retry_at = error[:300], retry_at
        self._record(ImportFailed(aggregate_id=str(self.id), occurred_at=at, error=self.last_error))


EVENT_TYPES: tuple[type[DomainEvent], ...] = (ImportFinished, ImportChecked, ImportFailed)
