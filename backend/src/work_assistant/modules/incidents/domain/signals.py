"""Signals: what the sources (and I) know about an investigation (F2 INC-FR-02, 11; S6.2).
Pure Python: no I/O.

A signal is evidence — the ticket, its comments, an error with its stack trace, an error-rate
chart, deployments, a note of mine. The app makes some from the sources (``added_by`` app);
re-reading a source replaces those, never mine.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

#: Made by the app from a source.
APP_KINDS = (
    "ticket", "comments", "pull_requests", "entity", "error_rate", "errors", "deployments",
    "issue", "incident", "slack_thread", "updates", "timeline", "ai_investigation",
)  # fmt: skip
#: Added by me (P7).
MY_KINDS = ("note", "stack_trace", "log_query", "metric", "slack_thread", "link")
MAX_TEXT = 20_000
MAX_TITLE = 200
MAX_SIGNALS = 200
CUT_NOTE = "\n\n… (cut: longer than 20,000 characters)"

#: Jira priority → severity (your answer, 2026-12-21).
JIRA_SEVERITY = {
    "highest": "SEV1", "blocker": "SEV1", "critical": "SEV1",
    "high": "SEV2", "major": "SEV2",
    "medium": "SEV3",
    "low": "SEV4", "lowest": "SEV4", "minor": "SEV4", "trivial": "SEV4",
}  # fmt: skip
#: New Relic issue priority → severity (P6).
NEW_RELIC_SEVERITY = {"critical": "SEV2", "high": "SEV3"}


def jira_severity(priority: str | None) -> str | None:
    return JIRA_SEVERITY.get((priority or "").strip().lower())


def new_relic_severity(priority: str | None) -> str | None:
    if not priority:
        return None
    return NEW_RELIC_SEVERITY.get(priority.strip().lower(), "SEV4")


_SEV_WORDS = {"critical": "SEV1", "major": "SEV2", "minor": "SEV3", "low": "SEV4"}


def incident_io_severity(name: str | None) -> str | None:
    """incident.io severities are named per organisation (your answer, 2026-12-22): a digit
    in the name maps to that number (``SEV 0``/``P1`` → SEV1, 4+ → SEV4); otherwise the usual
    words (Critical, Major, Minor, Low). ``incident_show`` doesn't give the organisation's
    full list, so an unknown name gives none and the severity stays mine to set."""
    if not name:
        return None
    digit = re.search(r"\d", name)
    if digit:
        return f"SEV{min(max(int(digit.group()), 1), 4)}"
    for word, severity in _SEV_WORDS.items():
        if word in name.lower():
            return severity
    return None


def error_rate_nrql(entity_type: str | None, guid: str) -> str:
    """The app's own NRQL (agents never write it here): APM error percentage, else the error
    count, over the last 24 hours in 30-minute buckets."""
    where = f"WHERE entityGuid = '{_quote(guid)}' SINCE 24 hours ago TIMESERIES 30 minutes"
    if (entity_type or "").upper() in ("APPLICATION", "APM_APPLICATION", "APM"):
        select = "SELECT percentage(count(*), WHERE error IS true) AS 'Error rate'"
        return f"{select} FROM Transaction {where}"
    return f"SELECT count(*) AS 'Errors' FROM TransactionError {where}"  # noqa: S608 - NRQL


def _quote(value: str) -> str:
    return value.replace("\\", "").replace("'", "")


def clip(text: str) -> str:
    if len(text) <= MAX_TEXT:
        return text
    return text[: MAX_TEXT - len(CUT_NOTE)] + CUT_NOTE


class SignalId(EntityId):
    prefix = "signal"


@dataclass(frozen=True, kw_only=True)
class SignalAdded(DomainEvent):
    event_type: ClassVar[str] = "Incidents.SignalAdded"
    investigation_id: str
    kind: str


@dataclass(frozen=True, kw_only=True)
class SignalChanged(DomainEvent):
    event_type: ClassVar[str] = "Incidents.SignalChanged"
    investigation_id: str


@dataclass(frozen=True, slots=True)
class Draft:
    """A signal a source read produced, before it's stored."""

    kind: str
    title: str
    body_md: str = ""
    data: dict[str, Any] | None = None
    url: str | None = None
    at: datetime | None = None


class Signal(AggregateRoot[SignalId]):
    def __init__(
        self,
        id: SignalId,  # noqa: A002
        *,
        investigation_id: str,
        source: str | None,
        kind: str,
        title: str,
        body_md: str,
        data: dict[str, Any],
        url: str | None,
        at: datetime | None,
        added_by: str,
        created_at: datetime,
        updated_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.investigation_id = investigation_id
        #: ``system:key`` of the source it came from; None for mine.
        self.source = source
        self.kind = kind
        self.title = title
        self.body_md = body_md
        self.data = data
        self.url = url
        self.at = at
        self.added_by = added_by
        self.created_at = created_at
        self.updated_at = updated_at

    @classmethod
    def from_source(
        cls, *, investigation_id: str, source: str, draft: Draft, created: datetime
    ) -> "Signal":
        if draft.kind not in APP_KINDS:
            raise InvalidValue(f"unknown signal kind {draft.kind}")
        signal = cls(
            SignalId.new(),
            investigation_id=investigation_id,
            source=source,
            kind=draft.kind,
            title=_title(draft.title),
            body_md=clip(draft.body_md),
            data=draft.data or {},
            url=draft.url,
            at=draft.at,
            added_by="app",
            created_at=created,
            updated_at=created,
        )
        signal._record(
            SignalAdded(
                aggregate_id=str(signal.id), occurred_at=created,
                investigation_id=investigation_id, kind=draft.kind,
            )
        )  # fmt: skip
        return signal

    @classmethod
    def from_agent(
        cls,
        *,
        investigation_id: str,
        run: int,
        kind: str,
        title: str,
        body_md: str,
        url: str | None,
        at: datetime,
    ) -> "Signal":
        """New evidence the investigator found (S6.3): one of my kinds, ``added_by`` agent,
        kept like mine but not editable."""
        if kind not in MY_KINDS:
            raise InvalidValue(f"the investigator's signal is one of {', '.join(MY_KINDS)}")
        signal = cls(
            SignalId.new(),
            investigation_id=investigation_id,
            source=f"agent:run-{run}",
            kind=kind,
            title=_title(title),
            body_md=clip(body_md),
            data={},
            url=_url(url),
            at=None,
            added_by="agent",
            created_at=at,
            updated_at=at,
        )
        signal._record(
            SignalAdded(
                aggregate_id=str(signal.id), occurred_at=at,
                investigation_id=investigation_id, kind=kind,
            )
        )  # fmt: skip
        return signal

    @classmethod
    def mine(
        cls,
        *,
        investigation_id: str,
        kind: str,
        title: str,
        body_md: str,
        url: str | None,
        at: datetime,
    ) -> "Signal":
        if kind not in MY_KINDS:
            raise InvalidValue(f"a signal you add is one of {', '.join(MY_KINDS)}")
        if not body_md.strip() and not (url or "").strip():
            raise InvalidValue("a signal needs some text or a link")
        signal = cls(
            SignalId.new(),
            investigation_id=investigation_id,
            source=None,
            kind=kind,
            title=_title(title),
            body_md=clip(body_md),
            data={},
            url=_url(url),
            at=None,
            added_by="me",
            created_at=at,
            updated_at=at,
        )
        signal._record(
            SignalAdded(
                aggregate_id=str(signal.id), occurred_at=at,
                investigation_id=investigation_id, kind=kind,
            )
        )  # fmt: skip
        return signal

    def edit(
        self,
        *,
        at: datetime,
        title: str | None = None,
        body_md: str | None = None,
        url: str | None = None,
    ) -> None:
        if self.added_by != "me":
            raise InvariantViolation("signals the app read can't be edited; collect again")
        if title is not None:
            self.title = _title(title)
        if body_md is not None:
            self.body_md = clip(body_md)
        if url is not None:
            self.url = _url(url)
        self.updated_at = at
        self._record(
            SignalChanged(
                aggregate_id=str(self.id), occurred_at=at, investigation_id=self.investigation_id
            )
        )


def _title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidValue("a signal needs a title")
    return cleaned[:MAX_TITLE]


def _url(url: str | None) -> str | None:
    value = (url or "").strip()
    if not value:
        return None
    if not value.startswith(("https://", "http://")):
        raise InvalidValue("a link starts with https://")
    return value[:2000]
