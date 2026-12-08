"""Shared value objects (specs/03-domain-model.md §2).

Value objects are frozen dataclasses: immutable, compared by value, validated on creation.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from work_assistant.shared_kernel.domain.errors import InvalidValue

# ----------------------------------------------------------------------------- enums


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class ExternalSystem(StrEnum):
    JIRA = "jira"
    GITHUB = "github"
    SLACK = "slack"
    NEWRELIC = "newrelic"
    INCIDENTIO = "incidentio"
    CONFLUENCE = "confluence"
    URL = "url"


class OutcomeKind(StrEnum):
    PULL_REQUEST = "pull_request"
    DOCUMENT = "document"
    SUMMARY = "summary"
    COMMIT = "commit"
    COMMENT = "comment"
    REPORT = "report"
    OTHER = "other"


class PeriodKind(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


# ----------------------------------------------------------------------------- references

_MODULE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class ExternalRef:
    """Pointer to something in another system, e.g. Jira ``CET-123`` or PR ``org/repo#42``."""

    system: ExternalSystem
    key: str
    url: str | None = None

    def __post_init__(self) -> None:
        if not self.key.strip():
            raise InvalidValue("ExternalRef.key must not be empty")
        if self.url is not None and not self.url.startswith(("https://", "http://")):
            raise InvalidValue(f"ExternalRef.url must be http(s): {self.url!r}")


@dataclass(frozen=True, slots=True)
class WorkItemRef:
    """Pointer to any item inside the app: ``{module, type, id}``. Crosses module boundaries
    without coupling modules to each other's classes."""

    module: str
    type: str
    id: str

    def __post_init__(self) -> None:
        for name in ("module", "type"):
            if not _MODULE_NAME.match(getattr(self, name)):
                raise InvalidValue(f"WorkItemRef.{name} must be snake_case")
        if not self.id:
            raise InvalidValue("WorkItemRef.id must not be empty")


@dataclass(frozen=True, slots=True)
class Tag:
    value: str

    def __post_init__(self) -> None:
        normalized = " ".join(self.value.strip().lower().split())
        if not normalized:
            raise InvalidValue("Tag must not be empty")
        if len(normalized) > 50:
            raise InvalidValue("Tag must be at most 50 characters")
        object.__setattr__(self, "value", normalized)


@dataclass(frozen=True, slots=True)
class Outcome:
    """A concrete deliverable produced by work (PR, doc, summary...)."""

    kind: OutcomeKind
    title: str
    created_at: datetime
    ref: ExternalRef | None = None
    content_md: str | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise InvalidValue("Outcome.title must not be empty")
        if self.created_at.tzinfo is None:
            raise InvalidValue("Outcome.created_at must be timezone-aware")


# ----------------------------------------------------------------------------- time

WEEK_STARTS_ON = 0  # Monday (decision 2026-12-08); date.weekday() numbering


@dataclass(frozen=True, slots=True)
class Period:
    """A day, week (Monday-Sunday) or month in the user's timezone.

    ``start`` and ``end`` are local dates, both inclusive.
    """

    kind: PeriodKind
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise InvalidValue("Period.end must not be before start")
        if self != Period.containing(self.kind, self.start):
            raise InvalidValue(f"{self.start}..{self.end} is not a calendar {self.kind}")

    @staticmethod
    def containing(kind: PeriodKind, day: date) -> "Period":
        match kind:
            case PeriodKind.DAY:
                start = end = day
            case PeriodKind.WEEK:
                start = day - timedelta(days=(day.weekday() - WEEK_STARTS_ON) % 7)
                end = start + timedelta(days=6)
            case PeriodKind.MONTH:
                start = day.replace(day=1)
                next_month = (start + timedelta(days=32)).replace(day=1)
                end = next_month - timedelta(days=1)
        return Period.__new_unchecked(kind, start, end)

    @staticmethod
    def __new_unchecked(kind: PeriodKind, start: date, end: date) -> "Period":
        period = object.__new__(Period)
        object.__setattr__(period, "kind", kind)
        object.__setattr__(period, "start", start)
        object.__setattr__(period, "end", end)
        return period

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end

    def utc_bounds(self, tz: ZoneInfo) -> tuple[datetime, datetime]:
        """[start, end) as UTC instants, for querying UTC timestamps in the database."""
        start = datetime.combine(self.start, datetime.min.time(), tzinfo=tz)
        end = datetime.combine(self.end + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        return start.astimezone(UTC), end.astimezone(UTC)

    def next(self) -> "Period":
        return Period.containing(self.kind, self.end + timedelta(days=1))

    def previous(self) -> "Period":
        return Period.containing(self.kind, self.start - timedelta(days=1))
