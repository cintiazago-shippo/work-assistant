"""Investigator and reproducer runs (F2 INC-FR-03, 06; S6.3, S6.5). Pure Python: no I/O.

One *Investigate* = one run of the ``incident-investigator`` agent (Opus, up to $3, read-only).
One *Write a failing test* = one run of the ``bug-reproducer`` (Opus, up to $5) on its own
local branch ``wa/inv-<n>-repro``. The run itself lives in the agents platform; this keeps
what the investigation needs: its number (per profile), which agent run it is, the repo and
commit, how it ended and, for the reproducer, the test and the app's verdict.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

STATUSES = ("running", "finished", "failed", "stopped")
PROFILES = ("investigator", "reproducer")
#: The app's verdict on a reproducer's test, after running it again (S6.5 P3).
VERDICTS = ("fails_as_expected", "not_reproduced", "fails_otherwise", "could_not_run")
VERDICT_LABEL = {
    "fails_as_expected": "fails as expected",
    "not_reproduced": "not reproduced",
    "fails_otherwise": "fails for another reason",
    "could_not_run": "couldn't run",
}
MAX_OUTPUT_LINES = 60


def repro_branch(investigation_number: int, run_number: int) -> str:
    """``wa/inv-12-repro``, then ``-2``, ``-3``… for later reproducer runs."""
    base = f"wa/inv-{investigation_number}-repro"
    return base if run_number == 1 else f"{base}-{run_number}"


def tail(output: str, lines: int = MAX_OUTPUT_LINES) -> str:
    return "\n".join(output.rstrip().splitlines()[-lines:])


def verdict(*, reproduced: bool, exit_code: int | None, output: str, failure: str) -> str:
    """P3: fails as expected only when the test fails again, the agent says it reproduced
    the bug, and the output shows the failure it reported."""
    if exit_code is None:
        return "could_not_run"
    if exit_code == 0 or not reproduced:
        return "not_reproduced"
    line = failure.strip()
    return "fails_as_expected" if line and line in output else "fails_otherwise"


@dataclass(frozen=True, slots=True)
class ReproResult:
    """What a reproducer run left: the test, how to run it and the app's verdict."""

    test_path: str
    test_name: str
    test_command: str
    failure: str
    why: str
    verdict: str
    output: str

    def __post_init__(self) -> None:
        if self.verdict not in VERDICTS:
            raise InvalidValue(f"unknown verdict {self.verdict}")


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


@dataclass(frozen=True, kw_only=True)
class FailingTestWritten(ActivityEvent):
    """A reproducer's test fails as expected (S6.5)."""

    event_type: ClassVar[str] = "Incidents.FailingTestWritten"
    investigation_id: str
    investigation_number: int
    title: str
    branch: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="incidents.failing_test_written",
            item=WorkItemRef("incidents", "investigation", self.investigation_id),
            summary=f"Wrote a failing test for #{self.investigation_number} · {self.title}",
        )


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
        profile: str = "investigator",
        hypothesis_id: str | None = None,
        branch: str | None = None,
        repro: ReproResult | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.profile = profile
        #: Reproducer: the hypothesis it tests (None: the root cause).
        self.hypothesis_id = hypothesis_id
        self.branch = branch
        self.repro = repro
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
        profile: str = "investigator",
        hypothesis_id: str | None = None,
        branch: str | None = None,
    ) -> "InvestigationRun":
        if number < 1:
            raise InvalidValue("runs are numbered from 1")
        if profile not in PROFILES:
            raise InvalidValue(f"unknown run profile {profile}")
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
            profile=profile,
            hypothesis_id=hypothesis_id,
            branch=branch,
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
        commit: str | None = None,
        repro: ReproResult | None = None,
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
        if commit:
            self.commit = commit
        if repro is not None:
            if self.profile != "reproducer":
                raise InvariantViolation("only a reproducer run has a test")
            self.repro = repro
        self._record(
            InvestigationRunFinished(
                aggregate_id=str(self.id),
                occurred_at=at,
                investigation_id=self.investigation_id,
                number=self.number,
                status=status,
            )
        )

    def failing_test_written(self, *, investigation_number: int, title: str, at: datetime) -> None:
        """Activity when the app confirmed the test fails as expected (S6.5)."""
        if self.repro is None or self.repro.verdict != "fails_as_expected":
            raise InvariantViolation("no test that fails as expected")
        self._record(
            FailingTestWritten(
                aggregate_id=str(self.id),
                occurred_at=at,
                investigation_id=self.investigation_id,
                investigation_number=investigation_number,
                title=title,
                branch=self.branch or "",
            )
        )


def by_profile(runs: "list[InvestigationRun]", profile: str) -> "list[InvestigationRun]":
    return [r for r in runs if r.profile == profile]


def latest(runs: "list[InvestigationRun]", profile: str) -> "InvestigationRun | None":
    return max(by_profile(runs, profile), key=lambda r: r.number, default=None)
