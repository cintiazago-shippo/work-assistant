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
    tickets: int = 0

    def activity(self) -> ActivityRecord:
        parts = [_count(self.prs, "PR")]
        if self.tickets:
            parts.append(_count(self.tickets, "ticket"))
        what = ", ".join(parts) + f" and {_count(self.reviews, 'review')}"
        return ActivityRecord(
            kind="impact.import_finished",
            item=WorkItemRef("impact", "import", self.aggregate_id),
            summary=f"Impact: imported {what}",
            metadata={"prs": self.prs, "reviews": self.reviews, "tickets": self.tickets},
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


def _windows(cursor: datetime | None, today: date, backfill_months: int) -> list[tuple[date, date]]:
    if cursor is None:
        return months_back(today, backfill_months)
    start = (cursor - OVERLAP).date()
    months = max(0, (today.year - start.year) * 12 + today.month - start.month)
    return [(max(first, start), last) for first, last in months_back(today, months)]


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
        tickets: int = 0,
        jira_cursor: datetime | None = None,
        jira_error: str | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.cursor = cursor
        self.tickets = tickets
        #: Jira has its own cursor: it may be connected later than GitHub (S3.5.2).
        self.jira_cursor = jira_cursor
        self.jira_error = jira_error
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
        return _windows(self.cursor, today, backfill_months)

    def jira_windows(self, today: date, backfill_months: int) -> list[tuple[date, date]]:
        """The same for Jira, from its own cursor."""
        return _windows(self.jira_cursor, today, backfill_months)

    def jira_result(self, *, ok: bool, at: datetime, error: str | None = None) -> None:
        """Jira's part of a run (no event of its own: saved with the run's outcome)."""
        if ok:
            self.jira_cursor, self.jira_error = at, None
        else:
            self.jira_error = (error or "Jira failed")[:300]

    def finished(
        self, *, cursor: datetime | None, prs: int, reviews: int, at: datetime, tickets: int = 0
    ) -> None:
        self.cursor = max(filter(None, (self.cursor, cursor)), default=at)
        self.last_success_at, self.last_error, self.retry_at = at, None, None
        self.prs, self.reviews, self.tickets = prs, reviews, tickets
        if prs or reviews or tickets:
            self._record(
                ImportFinished(
                    aggregate_id=str(self.id),
                    occurred_at=at,
                    prs=prs,
                    reviews=reviews,
                    tickets=tickets,
                )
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
