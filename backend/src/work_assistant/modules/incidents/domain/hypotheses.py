"""Hypotheses (F2 INC-FR-04, S6.3). Pure Python: no I/O.

A hypothesis is a possible cause with its confidence, the evidence for it and the next check
that would settle it. The investigator proposes them (``added_by`` agent, with its run) and I
add mine. I confirm, reject or edit any of them. Running again never changes mine, the ones I
confirmed, rejected or edited, or the root cause: a new hypothesis that continues an earlier
open agent one updates it, the rest are added (your answer Q1, 2026-12-22). Exactly one can be
the root cause: that rule lives on the Investigation, which keeps the hypothesis's id.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from urllib.parse import urlparse

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

MAX_STATEMENT = 1_000
MAX_EVIDENCE = 10
MAX_EVIDENCE_TEXT = 1_000
MAX_NEXT_CHECK = 1_000
MAX_HYPOTHESES = 50
STATUSES = ("open", "confirmed", "rejected")
ADDED_BY = ("agent", "me")


class HypothesisId(EntityId):
    prefix = "hypothesis"


@dataclass(frozen=True, slots=True)
class Evidence:
    text: str
    signal_id: str | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        text = self.text.strip()
        if not text:
            raise InvalidValue("evidence needs its text")
        if len(text) > MAX_EVIDENCE_TEXT:
            raise InvalidValue(f"evidence is at most {MAX_EVIDENCE_TEXT:,} characters")
        if self.url is not None and urlparse(self.url).scheme not in ("http", "https"):
            raise InvalidValue("an evidence link is an http(s) address")
        object.__setattr__(self, "text", text)


@dataclass(frozen=True, kw_only=True)
class HypothesisAdded(DomainEvent):
    event_type: ClassVar[str] = "Incidents.HypothesisAdded"
    investigation_id: str


@dataclass(frozen=True, kw_only=True)
class HypothesisChanged(DomainEvent):
    event_type: ClassVar[str] = "Incidents.HypothesisChanged"
    investigation_id: str


def _statement(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        raise InvalidValue("a hypothesis needs its statement")
    if len(text) > MAX_STATEMENT:
        raise InvalidValue(f"a statement is at most {MAX_STATEMENT:,} characters")
    return text


def _confidence(value: float) -> float:
    if not 0 <= value <= 1:
        raise InvalidValue("confidence is between 0 and 1")
    return round(float(value), 2)


def _evidence(items: tuple[Evidence, ...]) -> tuple[Evidence, ...]:
    if len(items) > MAX_EVIDENCE:
        raise InvalidValue(f"at most {MAX_EVIDENCE} pieces of evidence")
    return items


def _next_check(text: str) -> str:
    text = text.strip()
    if len(text) > MAX_NEXT_CHECK:
        raise InvalidValue(f"the next check is at most {MAX_NEXT_CHECK:,} characters")
    return text


class Hypothesis(AggregateRoot[HypothesisId]):
    def __init__(
        self,
        id: HypothesisId,  # noqa: A002
        *,
        investigation_id: str,
        statement: str,
        confidence: float,
        evidence: tuple[Evidence, ...],
        next_check: str,
        status: str,
        added_by: str,
        run: int | None,
        updated_by_run: int | None,
        edited: bool,
        created_at: datetime,
        updated_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.investigation_id = investigation_id
        self.statement = statement
        self.confidence = confidence
        self.evidence = evidence
        self.next_check = next_check
        self.status = status
        self.added_by = added_by
        self.run = run
        self.updated_by_run = updated_by_run
        self.edited = edited
        self.created_at = created_at
        self.updated_at = updated_at

    @classmethod
    def _new(
        cls,
        *,
        investigation_id: str,
        statement: str,
        confidence: float,
        evidence: tuple[Evidence, ...],
        next_check: str,
        added_by: str,
        run: int | None,
        at: datetime,
    ) -> "Hypothesis":
        item = cls(
            HypothesisId.new(),
            investigation_id=investigation_id,
            statement=_statement(statement),
            confidence=_confidence(confidence),
            evidence=_evidence(evidence),
            next_check=_next_check(next_check),
            status="open",
            added_by=added_by,
            run=run,
            updated_by_run=None,
            edited=False,
            created_at=at,
            updated_at=at,
        )
        item._record(
            HypothesisAdded(
                aggregate_id=str(item.id), occurred_at=at, investigation_id=investigation_id
            )
        )
        return item

    @classmethod
    def mine(
        cls,
        *,
        investigation_id: str,
        statement: str,
        at: datetime,
        confidence: float = 0.5,
        evidence: tuple[Evidence, ...] = (),
        next_check: str = "",
    ) -> "Hypothesis":
        return cls._new(
            investigation_id=investigation_id,
            statement=statement,
            confidence=confidence,
            evidence=evidence,
            next_check=next_check,
            added_by="me",
            run=None,
            at=at,
        )

    @classmethod
    def from_run(
        cls,
        *,
        investigation_id: str,
        run: int,
        statement: str,
        confidence: float,
        evidence: tuple[Evidence, ...],
        next_check: str,
        at: datetime,
    ) -> "Hypothesis":
        if not evidence:
            raise InvalidValue("the investigator's hypothesis needs evidence")
        return cls._new(
            investigation_id=investigation_id,
            statement=statement,
            confidence=confidence,
            evidence=evidence,
            next_check=next_check,
            added_by="agent",
            run=run,
            at=at,
        )

    @property
    def run_may_update(self) -> bool:
        """Only an open agent hypothesis I haven't edited (Q1)."""
        return self.added_by == "agent" and self.status == "open" and not self.edited

    def update_from_run(
        self,
        *,
        run: int,
        confidence: float,
        evidence: tuple[Evidence, ...],
        next_check: str,
        at: datetime,
    ) -> None:
        if not self.run_may_update:
            raise InvariantViolation("a run only updates an open hypothesis of its own")
        self.confidence = _confidence(confidence)
        self.evidence = _evidence(evidence) or self.evidence
        self.next_check = _next_check(next_check) or self.next_check
        self.updated_by_run = run
        self._changed(at)

    def edit(
        self,
        *,
        at: datetime,
        statement: str | None = None,
        confidence: float | None = None,
        evidence: tuple[Evidence, ...] | None = None,
        next_check: str | None = None,
    ) -> None:
        changed = False
        if statement is not None and _statement(statement) != self.statement:
            self.statement, changed = _statement(statement), True
        if confidence is not None and _confidence(confidence) != self.confidence:
            self.confidence, changed = _confidence(confidence), True
        if evidence is not None and _evidence(evidence) != self.evidence:
            self.evidence, changed = evidence, True
        if next_check is not None and _next_check(next_check) != self.next_check:
            self.next_check, changed = _next_check(next_check), True
        if changed:
            if self.added_by == "agent":
                self.edited = True
            self._changed(at)

    def set_status(self, status: str, *, at: datetime) -> None:
        if status not in STATUSES:
            raise InvalidValue(f"unknown status {status}")
        if status != self.status:
            self.status = status
            self._changed(at)

    def _changed(self, at: datetime) -> None:
        self.updated_at = at
        self._record(
            HypothesisChanged(
                aggregate_id=str(self.id), occurred_at=at, investigation_id=self.investigation_id
            )
        )


def ranked(items: list[Hypothesis]) -> list[Hypothesis]:
    """Rejected last; otherwise by confidence, then newest."""
    return sorted(
        items,
        key=lambda h: (h.status == "rejected", -h.confidence, -h.created_at.timestamp()),
    )
