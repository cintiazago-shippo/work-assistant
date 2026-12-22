"""Investigation aggregate (F2 Incidents & Bugs, 03). Pure Python: no frameworks, no I/O.

An investigation of a production incident or a bug: what it is, how bad, where it stands and
where its signals come from. Signals (S6.2), hypotheses and the timeline (S6.3) are their own
aggregates; the root cause's hypothesis id lives here, so "exactly one root cause" (INC-FR-04)
is enforced in one place.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import ClassVar

from work_assistant.modules.incidents.domain.sources import STATES, SourceRef
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

MAX_TITLE = 200
MAX_NOTES = 20_000
MAX_SOURCES = 20
KINDS = ("incident", "bug")
SEVERITIES = ("SEV1", "SEV2", "SEV3", "SEV4")
STATUSES = ("open", "investigating", "mitigated", "resolved", "closed")
#: Moves I can make freely (F2): resolving needs a root cause or "unknown" (S6.4).
_WORKING = ("open", "investigating", "mitigated")


class InvestigationId(EntityId):
    prefix = "investigation"


@dataclass(frozen=True, kw_only=True)
class InvestigationOpened(ActivityEvent):
    event_type: ClassVar[str] = "Incidents.InvestigationOpened"
    number: int
    title: str
    kind: str
    severity: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="incidents.investigation_opened",
            item=WorkItemRef("incidents", "investigation", self.aggregate_id),
            summary=f"Opened investigation #{self.number} · {self.title}",
            metadata={"kind": self.kind, "severity": self.severity},
        )


@dataclass(frozen=True, kw_only=True)
class InvestigationChanged(DomainEvent):
    """Title, kind, severity, notes, status or sources changed (the page refreshes)."""

    event_type: ClassVar[str] = "Incidents.InvestigationChanged"
    status: str


@dataclass(frozen=True, kw_only=True)
class InvestigationResolved(ActivityEvent):
    event_type: ClassVar[str] = "Incidents.InvestigationResolved"
    number: int
    title: str
    root_cause: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="incidents.investigation_resolved",
            item=WorkItemRef("incidents", "investigation", self.aggregate_id),
            summary=f"Resolved investigation #{self.number} · {self.title}",
            metadata={"root_cause": self.root_cause},
        )


@dataclass(frozen=True, kw_only=True)
class InvestigationStatusChanged(DomainEvent):
    """For the timeline's status entries (S6.3)."""

    event_type: ClassVar[str] = "Incidents.InvestigationStatusChanged"
    previous: str
    status: str


@dataclass(frozen=True, kw_only=True)
class RootCauseMarked(ActivityEvent):
    event_type: ClassVar[str] = "Incidents.RootCauseMarked"
    number: int
    root_cause: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="incidents.root_cause_marked",
            item=WorkItemRef("incidents", "investigation", self.aggregate_id),
            summary=f"Marked the root cause of #{self.number} · {self.root_cause}",
        )


MAX_ROOT_CAUSE = 20_000


def clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidValue("title must not be empty")
    if len(cleaned) > MAX_TITLE:
        raise InvalidValue(f"title must be at most {MAX_TITLE} characters")
    return cleaned


def _choice(value: str, allowed: tuple[str, ...], what: str) -> str:
    if value not in allowed:
        raise InvalidValue(f"{what} must be one of {', '.join(allowed)}")
    return value


class Investigation(AggregateRoot[InvestigationId]):
    def __init__(
        self,
        id: InvestigationId,  # noqa: A002
        *,
        number: int,
        kind: str,
        title: str,
        severity: str,
        status: str,
        sources: tuple[SourceRef, ...],
        notes_md: str,
        root_cause_md: str | None,
        root_cause_unknown: bool,
        opened_at: datetime,
        updated_at: datetime,
        resolved_at: datetime | None = None,
        closed_at: datetime | None = None,
        root_cause_hypothesis_id: str | None = None,
        fix_task_id: str | None = None,
        fix_task_title: str | None = None,
        fix_task_done: bool = False,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.root_cause_hypothesis_id = root_cause_hypothesis_id
        #: The Task that fixes it (S6.4, INC-FR-07), and whether it's done (the hint).
        self.fix_task_id = fix_task_id
        self.fix_task_title = fix_task_title
        self.fix_task_done = fix_task_done
        self.number = number
        self.kind = kind
        self.title = title
        self.severity = severity
        self.status = status
        self.sources = sources
        self.notes_md = notes_md
        self.root_cause_md = root_cause_md
        self.root_cause_unknown = root_cause_unknown
        self.opened_at = opened_at
        self.updated_at = updated_at
        self.resolved_at = resolved_at
        self.closed_at = closed_at

    @classmethod
    def open(
        cls,
        *,
        number: int,
        title: str,
        at: datetime,
        source: SourceRef | None = None,
        kind: str | None = None,
        severity: str | None = None,
    ) -> "Investigation":
        """Kind defaults to ``incident`` for an alert or incident.io, else ``bug``; SEV3."""
        default_kind = "incident" if source is not None and source.alerting else "bug"
        item = cls(
            InvestigationId.new(),
            number=number,
            kind=_choice(kind or default_kind, KINDS, "kind"),
            title=clean_title(title),
            severity=_choice(severity or "SEV3", SEVERITIES, "severity"),
            status="open",
            sources=(source,) if source is not None else (),
            notes_md="",
            root_cause_md=None,
            root_cause_unknown=False,
            opened_at=at,
            updated_at=at,
        )
        item._record(
            InvestigationOpened(
                aggregate_id=str(item.id),
                occurred_at=at,
                number=number,
                title=item.title,
                kind=item.kind,
                severity=item.severity,
            )
        )
        return item

    # --- edits ------------------------------------------------------------------------

    def edit(
        self,
        *,
        at: datetime,
        title: str | None = None,
        kind: str | None = None,
        severity: str | None = None,
        notes_md: str | None = None,
        root_cause_md: str | None = None,
    ) -> None:
        changed = False
        if root_cause_md is not None and root_cause_md.strip() != (self.root_cause_md or ""):
            if len(root_cause_md) > MAX_ROOT_CAUSE:
                raise InvalidValue(f"the root cause is at most {MAX_ROOT_CAUSE:,} characters")
            self.root_cause_md = root_cause_md.strip() or None
            if self.root_cause_md:
                self.root_cause_unknown = False
            changed = True
        if title is not None and clean_title(title) != self.title:
            self.title, changed = clean_title(title), True
        if kind is not None and _choice(kind, KINDS, "kind") != self.kind:
            self.kind, changed = kind, True
        if severity is not None and _choice(severity, SEVERITIES, "severity") != self.severity:
            self.severity, changed = severity, True
        if notes_md is not None and notes_md != self.notes_md:
            if len(notes_md) > MAX_NOTES:
                raise InvalidValue(f"notes are at most {MAX_NOTES:,} characters")
            self.notes_md, changed = notes_md, True
        if changed:
            self._changed(at)

    def add_source(self, source: SourceRef, *, at: datetime) -> None:
        """The same system and key twice is a no-op."""
        if any((s.system, s.key) == (source.system, source.key) for s in self.sources):
            return
        if len(self.sources) >= MAX_SOURCES:
            raise InvariantViolation(f"an investigation has at most {MAX_SOURCES} sources")
        self.sources = (*self.sources, source)
        self._changed(at)

    def source_state(
        self,
        ref: str,
        state: str,
        *,
        at: datetime,
        reason: str | None = None,
        took_ms: int | None = None,
    ) -> None:
        """Where reading a source stands (S6.2); a source removed meanwhile is ignored."""
        if state not in STATES:
            raise InvalidValue(f"unknown source state {state}")
        changed = False
        sources = []
        for old in self.sources:
            s = old
            if s.ref == ref:
                done = state not in ("pending", "collecting")
                s = replace(
                    s,
                    state=state,
                    reason=reason,
                    collected_at=at if done else s.collected_at,
                    took_ms=took_ms if done else s.took_ms,
                )
                changed = True
            sources.append(s)
        if changed:
            self.sources = tuple(sources)
            self._changed(at)

    def remove_source(self, index: int, *, at: datetime) -> None:
        if not 0 <= index < len(self.sources):
            raise InvalidValue("no such source")
        self.sources = self.sources[:index] + self.sources[index + 1 :]
        self._changed(at)

    # --- status (F2: resolved needs a root cause or "unknown") --------------------------

    def move(self, status: str, *, at: datetime) -> None:
        """Among open / investigating / mitigated freely; back from resolved or closed to
        investigating (reopen); closed only from resolved. Resolving is ``resolve``."""
        _choice(status, STATUSES, "status")
        if status == self.status:
            return
        if status == "resolved":
            raise InvariantViolation("resolve it with its root cause, or mark the cause unknown")
        if status == "closed":
            if self.status != "resolved":
                raise InvariantViolation("only a resolved investigation can be closed")
            self.closed_at = at
        elif self.status in ("resolved", "closed"):
            if status != "investigating":
                raise InvariantViolation("a resolved investigation reopens as investigating")
            self.resolved_at = self.closed_at = None
        self._set_status(status, at)

    def start_investigating(self, *, at: datetime) -> None:
        """The first *Investigate* moves an open investigation on (S6.3)."""
        if self.status == "open":
            self._set_status("investigating", at)

    def mark_root_cause(self, hypothesis_id: str, statement: str, *, at: datetime) -> None:
        """Exactly one: marking another moves the mark; the text starts from its statement."""
        if self.root_cause_hypothesis_id == hypothesis_id:
            return
        self.root_cause_hypothesis_id = hypothesis_id
        self.root_cause_md = statement.strip()
        self.root_cause_unknown = False
        self._changed(at)
        self._record(
            RootCauseMarked(
                aggregate_id=str(self.id),
                occurred_at=at,
                number=self.number,
                root_cause=self.root_cause_md.splitlines()[0][:200],
            )
        )

    def unmark_root_cause(self, *, at: datetime) -> None:
        if self.root_cause_hypothesis_id is None:
            return
        self.root_cause_hypothesis_id = None
        self.root_cause_md = None
        self._changed(at)

    def link_fix_task(self, task_id: str, title: str, *, at: datetime) -> None:
        """*Create fix task* (INC-FR-07): needs a root cause, not "unknown"."""
        if not self.root_cause_md or self.root_cause_unknown:
            raise InvariantViolation(
                "a fix task needs the root cause: mark or write it first", code="NO_ROOT_CAUSE"
            )
        self.fix_task_id, self.fix_task_title, self.fix_task_done = task_id, title, False
        self._changed(at)

    def fix_task_finished(self, done: bool, *, at: datetime) -> None:
        """The fix task is done (or reopened): only a hint to resolve; status stays mine."""
        if self.fix_task_id and done != self.fix_task_done:
            self.fix_task_done = done
            self._changed(at)

    @property
    def allowed_moves(self) -> tuple[str, ...]:
        """What the header's status menu offers (S6.4): resolving goes through ``resolve``."""
        if self.status == "closed":
            return ("investigating",)
        if self.status == "resolved":
            return ("investigating", "closed")
        return tuple(
            s for s in ("open", "investigating", "mitigated", "resolved") if s != self.status
        )

    def _set_status(self, status: str, at: datetime) -> None:
        previous, self.status = self.status, status
        self._changed(at)
        self._record(
            InvestigationStatusChanged(
                aggregate_id=str(self.id), occurred_at=at, previous=previous, status=status
            )
        )

    def resolve(self, *, at: datetime, root_cause_md: str | None, unknown: bool = False) -> None:
        text = (root_cause_md or "").strip()
        if not text and not unknown:
            raise InvariantViolation("resolving needs the root cause, or the cause marked unknown")
        if self.status in ("resolved", "closed"):
            raise InvariantViolation("already resolved")
        self.root_cause_md = None if unknown else text
        self.root_cause_unknown = unknown
        if unknown:
            self.root_cause_hypothesis_id = None
        self.resolved_at = at
        self._set_status("resolved", at)
        self._record(
            InvestigationResolved(
                aggregate_id=str(self.id),
                occurred_at=at,
                number=self.number,
                title=self.title,
                root_cause="Unknown" if unknown else text.splitlines()[0][:200],
            )
        )

    @property
    def root_cause_line(self) -> str | None:
        """For the list: the first line, "Unknown", or None."""
        if self.root_cause_unknown:
            return "Unknown"
        if self.root_cause_md:
            return self.root_cause_md.strip().splitlines()[0][:200]
        return None

    def _changed(self, at: datetime) -> None:
        self.updated_at = at
        self._record(
            InvestigationChanged(aggregate_id=str(self.id), occurred_at=at, status=self.status)
        )
