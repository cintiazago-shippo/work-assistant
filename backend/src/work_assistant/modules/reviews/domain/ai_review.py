"""AiReview aggregate (specs/03 AiReview, F4 REV-FR-03, S5.3). Pure Python: no I/O.

One per ``pr-reviewer`` run on a review request; the latest is shown. It reviewed one head
commit: after new commits it is *stale* and can be run again.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.modules.reviews.domain.diff import DiffLines
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

MAX_FINDINGS = 30
SEVERITIES = ("blocker", "major", "minor", "nit")
CATEGORIES = ("bug", "security", "performance", "test_gap", "style")
RISKS = ("low", "medium", "high")
SIDES = ("new", "old")


class AiReviewId(EntityId):
    prefix = "ai_review"


class AiState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True, kw_only=True)
class Finding:
    id: str
    file: str
    line: int
    side: str
    severity: str
    category: str
    message: str
    suggested_comment: str
    #: On a line of the diff (an inline comment can go there); else a file note.
    on_diff: bool


@dataclass(frozen=True, slots=True)
class Outcome:
    """What I did with a finding (S5.4): ``accepted`` (into ``draft_id``) or ``dismissed``."""

    state: str
    draft_id: str | None = None


class InvalidOutput(ValueError):
    """The run's output doesn't match the pr-reviewer's shape."""


@dataclass(frozen=True, kw_only=True)
class AiReviewStarted(DomainEvent):
    event_type: ClassVar[str] = "Reviews.AiReviewStarted"
    request_id: str
    run_id: str


@dataclass(frozen=True, kw_only=True)
class AiFindingHandled(DomainEvent):
    """I accepted, dismissed or reopened a finding."""

    event_type: ClassVar[str] = "Reviews.AiFindingHandled"
    request_id: str
    finding_id: str


@dataclass(frozen=True, kw_only=True)
class AiReviewFinished(DomainEvent):
    event_type: ClassVar[str] = "Reviews.AiReviewFinished"
    request_id: str
    state: str
    findings: int


class AiReview(AggregateRoot[AiReviewId]):
    def __init__(
        self,
        id: AiReviewId,  # noqa: A002
        *,
        request_id: str,
        run_id: str,
        head_sha: str,
        state: AiState,
        checkout: bool,
        checkout_note: str | None,
        diff: Mapping[str, DiffLines],
        started_at: datetime,
        model: str = "opus",
        summary: str | None = None,
        risk: str | None = None,
        risk_reason: str | None = None,
        findings: tuple[Finding, ...] = (),
        cost_usd: float | None = None,
        finished_at: datetime | None = None,
        error: str | None = None,
        outcomes: dict[str, Outcome] | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.outcomes = dict(outcomes or {})
        self.request_id = request_id
        self.run_id = run_id
        self.head_sha = head_sha
        self.state = state
        self.checkout = checkout
        self.checkout_note = checkout_note
        self.diff = dict(diff)
        self.started_at = started_at
        self.model = model
        self.summary = summary
        self.risk = risk
        self.risk_reason = risk_reason
        self.findings = findings
        self.cost_usd = cost_usd
        self.finished_at = finished_at
        self.error = error

    @classmethod
    def start(
        cls,
        *,
        request_id: str,
        run_id: str,
        head_sha: str,
        checkout: bool,
        checkout_note: str | None,
        diff: Mapping[str, DiffLines],
        at: datetime,
    ) -> "AiReview":
        review = cls(
            AiReviewId.new(),
            request_id=request_id,
            run_id=run_id,
            head_sha=head_sha,
            state=AiState.RUNNING,
            checkout=checkout,
            checkout_note=checkout_note,
            diff=diff,
            started_at=at,
        )
        review._record(
            AiReviewStarted(
                aggregate_id=str(review.id), occurred_at=at, request_id=request_id, run_id=run_id
            )
        )
        return review

    @property
    def running(self) -> bool:
        return self.state is AiState.RUNNING

    def stale(self, head_sha: str) -> bool:
        """For an older commit than the PR's head now."""
        return self.head_sha != head_sha

    def finding(self, finding_id: str) -> Finding:
        found = next((f for f in self.findings if f.id == finding_id), None)
        if found is None:
            raise InvariantViolation(f"this AI review has no finding {finding_id}")
        return found

    def accept(self, finding_id: str, draft_id: str, *, at: datetime) -> None:
        self._handle(finding_id, Outcome("accepted", draft_id), at)

    def dismiss(self, finding_id: str, *, at: datetime) -> None:
        self._handle(finding_id, Outcome("dismissed"), at)

    def reopen(self, finding_id: str, *, at: datetime) -> None:
        self.finding(finding_id)
        if self.outcomes.pop(finding_id, None) is not None:
            self._handled(finding_id, at)

    def open_findings(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.id not in self.outcomes)

    def _handle(self, finding_id: str, outcome: Outcome, at: datetime) -> None:
        self.finding(finding_id)
        if self.state is not AiState.DONE:
            raise InvariantViolation("only a finished AI review's findings can be handled")
        if finding_id in self.outcomes:
            raise InvariantViolation("this finding was already handled: reopen it first")
        self.outcomes[finding_id] = outcome
        self._handled(finding_id, at)

    def _handled(self, finding_id: str, at: datetime) -> None:
        self._record(
            AiFindingHandled(
                aggregate_id=str(self.id),
                occurred_at=at,
                request_id=self.request_id,
                finding_id=finding_id,
            )
        )

    def finish(self, output: object, *, cost_usd: float | None, at: datetime) -> None:
        """The run succeeded: keep what it found, or fail when its output is malformed."""
        self._require_running()
        try:
            summary, risk, reason, findings = self._parse(output)
        except InvalidOutput as error:
            self.fail(f"the review came back malformed: {error}", cost_usd=cost_usd, at=at)
            return
        self.summary, self.risk, self.risk_reason, self.findings = summary, risk, reason, findings
        self._end(AiState.DONE, cost_usd, at)

    def fail(self, reason: str, *, cost_usd: float | None, at: datetime) -> None:
        self._require_running()
        self.error = reason[:1000]
        self._end(AiState.FAILED, cost_usd, at)

    def cancel(self, *, cost_usd: float | None, at: datetime) -> None:
        self._require_running()
        self._end(AiState.CANCELLED, cost_usd, at)

    def _require_running(self) -> None:
        if not self.running:
            raise InvariantViolation("this AI review has already finished")

    def _end(self, state: AiState, cost_usd: float | None, at: datetime) -> None:
        self.state = state
        self.cost_usd = cost_usd
        self.finished_at = at
        self._record(
            AiReviewFinished(
                aggregate_id=str(self.id),
                occurred_at=at,
                request_id=self.request_id,
                state=state.value,
                findings=len(self.findings),
            )
        )

    def _parse(self, output: object) -> tuple[str, str, str, tuple[Finding, ...]]:
        if not isinstance(output, Mapping):
            raise InvalidOutput("no structured output")
        summary = _text(output.get("summary"), "summary")
        risk = output.get("risk")
        if not isinstance(risk, Mapping) or risk.get("level") not in RISKS:
            raise InvalidOutput("risk.level must be low, medium or high")
        reason = _text(risk.get("reason"), "risk.reason")
        raw = output.get("findings")
        if not isinstance(raw, list):
            raise InvalidOutput("findings must be a list")
        findings = []
        for n, item in enumerate(raw[:MAX_FINDINGS], start=1):
            if not isinstance(item, Mapping):
                raise InvalidOutput(f"finding {n} is not an object")
            line, side = item.get("line"), item.get("side")
            if not isinstance(line, int) or line < 1 or side not in SIDES:
                raise InvalidOutput(f"finding {n}: line and side")
            if item.get("severity") not in SEVERITIES or item.get("category") not in CATEGORIES:
                raise InvalidOutput(f"finding {n}: severity or category")
            file = _text(item.get("file"), f"finding {n} file")
            lines = self.diff.get(file)
            findings.append(
                Finding(
                    id=f"f{n}",
                    file=file,
                    line=line,
                    side=str(side),
                    severity=str(item["severity"]),
                    category=str(item["category"]),
                    message=_text(item.get("message"), f"finding {n} message"),
                    suggested_comment=_text(
                        item.get("suggested_comment"), f"finding {n} suggested comment"
                    ),
                    on_diff=lines is not None and lines.has(str(side), line),
                )
            )
        return summary, str(risk["level"]), reason, tuple(findings)


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidOutput(f"{what} is missing")
    return value.strip()[:4000]
