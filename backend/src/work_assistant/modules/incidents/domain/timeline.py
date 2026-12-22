"""The timeline (F2 INC-FR-05, S6.3). Pure Python: no I/O.

Entries in time order, each marked by who added it: ``source`` (deployments, the incident.io
timeline and reported time, an issue's start — written by collection and replaced when that
source is collected again), ``agent`` (from investigator runs, kept), ``me`` (my notes:
editable and removable) and ``status`` (status changes).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from urllib.parse import urlparse

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

MAX_WHAT = 500
MAX_ENTRIES = 500
KINDS = ("source", "agent", "me", "status")


class TimelineEntryId(EntityId):
    prefix = "timeline"


@dataclass(frozen=True, kw_only=True)
class TimelineChanged(DomainEvent):
    event_type: ClassVar[str] = "Incidents.TimelineChanged"
    investigation_id: str


@dataclass(frozen=True, slots=True)
class TimelineDraft:
    """An entry a source read or a run produced, before it's stored."""

    at: datetime
    what: str
    url: str | None = None
    signal_id: str | None = None


def _what(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        raise InvalidValue("a timeline entry needs its text")
    return text[:MAX_WHAT]


def _url(url: str | None) -> str | None:
    url = (url or "").strip() or None
    if url is not None and urlparse(url).scheme not in ("http", "https"):
        raise InvalidValue("a link is an http(s) address")
    return url


class TimelineEntry(AggregateRoot[TimelineEntryId]):
    def __init__(
        self,
        id: TimelineEntryId,  # noqa: A002
        *,
        investigation_id: str,
        at: datetime,
        what: str,
        kind: str,
        url: str | None,
        signal_id: str | None,
        source: str | None,
        run: int | None,
        created_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.investigation_id = investigation_id
        self.at = at
        self.what = what
        self.kind = kind
        self.url = url
        self.signal_id = signal_id
        self.source = source
        self.run = run
        self.created_at = created_at

    @classmethod
    def new(
        cls,
        *,
        investigation_id: str,
        kind: str,
        draft: TimelineDraft,
        created: datetime,
        source: str | None = None,
        run: int | None = None,
    ) -> "TimelineEntry":
        if kind not in KINDS:
            raise InvalidValue(f"unknown timeline kind {kind}")
        if draft.at.tzinfo is None:
            raise InvalidValue("a timeline time needs its time zone")
        entry = cls(
            TimelineEntryId.new(),
            investigation_id=investigation_id,
            at=draft.at,
            what=_what(draft.what),
            kind=kind,
            url=_url(draft.url),
            signal_id=draft.signal_id,
            source=source,
            run=run,
            created_at=created,
        )
        entry._record(
            TimelineChanged(
                aggregate_id=str(entry.id), occurred_at=created, investigation_id=investigation_id
            )
        )
        return entry

    def edit(
        self, *, at: datetime, when: datetime | None, what: str | None, url: str | None
    ) -> None:
        """Only my notes."""
        if self.kind != "me":
            raise InvariantViolation("only your notes can be edited")
        if when is not None:
            if when.tzinfo is None:
                raise InvalidValue("a timeline time needs its time zone")
            self.at = when
        if what is not None:
            self.what = _what(what)
        if url is not None:
            self.url = _url(url)
        self._record(
            TimelineChanged(
                aggregate_id=str(self.id), occurred_at=at, investigation_id=self.investigation_id
            )
        )


def in_order(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    return sorted(entries, key=lambda e: (e.at, e.created_at))
