"""Investigator runs (F2 INC-FR-03, S6.3). Pure Python: no I/O.

One *Investigate* = one run of the ``incident-investigator`` agent (Opus, up to $3, read-only).
The run itself lives in the agents platform; this keeps what the investigation needs: its
number, which agent run it is, the repo and commit it read, and how it ended.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

STATUSES = ("running", "finished", "failed", "stopped")


class InvestigationRunId(EntityId):
    prefix = "investigation_run"


@dataclass(frozen=True, kw_only=True)
class InvestigationRunStarted(DomainEvent):
    event_type: ClassVar[str] = "Incidents.InvestigationRunStarted"
    investigation_id: str
    number: int


@dataclass(frozen=True, kw_only=True)
class InvestigationRunFinished(DomainEvent):
    event_type: ClassVar[str] = "Incidents.InvestigationRunFinished"
    investigation_id: str
    number: int
    status: str


class InvestigationRun(AggregateRoot[InvestigationRunId]):
    def __init__(
        self,
        id: InvestigationRunId,  # noqa: A002
        *,
        investigation_id: str,
        number: int,
        agent_run_id: str,
        repo: str | None,
        commit: str | None,
        repo_note: str | None,
        status: str,
        summary: str,
        reason: str | None,
        cost_usd: float | None,
        counts: dict[str, int],
        started_at: datetime,
        finished_at: datetime | None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.investigation_id = investigation_id
        self.number = number
        self.agent_run_id = agent_run_id
        self.repo = repo
        self.commit = commit
        self.repo_note = repo_note
        self.status = status
        self.summary = summary
        self.reason = reason
        self.cost_usd = cost_usd
        self.counts = counts
        self.started_at = started_at
        self.finished_at = finished_at

    @classmethod
    def start(
        cls,
        *,
        investigation_id: str,
        number: int,
        agent_run_id: str,
        repo: str | None,
        commit: str | None,
        repo_note: str | None,
        at: datetime,
    ) -> "InvestigationRun":
        if number < 1:
            raise InvalidValue("runs are numbered from 1")
        run = cls(
            InvestigationRunId.new(),
            investigation_id=investigation_id,
            number=number,
            agent_run_id=agent_run_id,
            repo=repo,
            commit=commit,
            repo_note=repo_note,
            status="running",
            summary="",
            reason=None,
            cost_usd=None,
            counts={},
            started_at=at,
            finished_at=None,
        )
        run._record(
            InvestigationRunStarted(
                aggregate_id=str(run.id),
                occurred_at=at,
                investigation_id=investigation_id,
                number=number,
            )
        )
        return run

    def finish(
        self,
        *,
        status: str,
        at: datetime,
        summary: str = "",
        reason: str | None = None,
        cost_usd: float | None = None,
        counts: dict[str, int] | None = None,
    ) -> None:
        if status not in STATUSES or status == "running":
            raise InvalidValue(f"a run finishes as finished, failed or stopped, not {status}")
        if self.status != "running":
            raise InvariantViolation("the run already ended")
        self.status = status
        self.summary = summary.strip()[:4_000]
        self.reason = reason
        self.cost_usd = cost_usd
        self.counts = dict(counts or {})
        self.finished_at = at
        self._record(
            InvestigationRunFinished(
                aggregate_id=str(self.id),
                occurred_at=at,
                investigation_id=self.investigation_id,
                number=self.number,
                status=status,
            )
        )
