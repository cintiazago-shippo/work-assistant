"""Plan steps at work (F3 TSK-FR-04, 05, S3.5): each step runs the ``implementer`` in its
own worktree and branch, stacked on the previous step in the same repo (M3-D1, D2).

Pure Python. A ``StepRun`` is the state of one step of the approved plan: its branch, what
it started from, its agent runs (re-runs and follow-ups, oldest first) and how it is going.
"""

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_SLUG = 30
MAX_SUMMARY = 4_000
MAX_REASON = 500


class StepStatus(StrEnum):
    NOT_STARTED = "not_started"
    #: Waiting for the previous step in a *Start all* chain (M3-D24).
    QUEUED = "queued"
    RUNNING = "running"
    #: Its run waits for my approval.
    WAITING = "waiting"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_active(self) -> bool:
        return self in (StepStatus.RUNNING, StepStatus.WAITING)


@dataclass(frozen=True, slots=True)
class StepRun:
    n: int
    branch: str
    #: The earlier step's branch it was made from (M3-D2); ``None``: the repo's base branch.
    start_point: str | None
    status: StepStatus
    #: Its agent runs, oldest first; the last one is the current run.
    run_ids: tuple[str, ...] = ()
    started_at: datetime | None = None
    finished_at: datetime | None = None
    #: Sum of its finished runs' costs.
    cost_usd: float = 0.0
    #: The last run's final message.
    summary: str | None = None
    #: Why the last run failed or stopped.
    reason: str | None = None
    #: Its draft PR (S3.6): proposed when the step is done, then opened on my approval.
    pr: "PullRequestProposal | None" = None

    @property
    def run_id(self) -> str | None:
        return self.run_ids[-1] if self.run_ids else None

    def started(self, run_id: str, at: datetime) -> "StepRun":
        return replace(
            self,
            status=StepStatus.RUNNING,
            run_ids=(*self.run_ids, run_id),
            started_at=self.started_at or at,
            finished_at=None,
            reason=None,
        )

    def finished(
        self,
        status: StepStatus,
        at: datetime,
        *,
        cost_usd: float,
        summary: str | None,
        reason: str | None,
    ) -> "StepRun":
        return replace(
            self,
            status=status,
            finished_at=at,
            cost_usd=round(self.cost_usd + max(cost_usd, 0.0), 4),
            summary=(summary or "").strip()[:MAX_SUMMARY] or self.summary,
            reason=(reason or "").strip()[:MAX_REASON] or None,
        )


def slug(text: str, limit: int = MAX_SLUG) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return words[:limit].strip("-") or "step"


def step_branch(*, n: int, title: str, jira_key: str | None, task_id: str) -> str:
    """``wa/<KEY>-<n>-<slug>`` (M3-D1); without a Jira key ``wa/task-<6 chars>-<n>-<slug>``."""
    key = jira_key or f"task-{re.sub(r'[^a-z0-9]', '', task_id.lower())[-6:]}"
    return f"wa/{key}-{n}-{slug(title)}"


MAX_PR_TITLE = 120
MAX_PR_BODY = 60_000
MAX_DIFF_STAT = 20_000
MAX_COMMITS = 100


class PrStatus(StrEnum):
    #: The card waits for my approval (M3-D29).
    PROPOSED = "proposed"
    #: *Not now*: the step keeps an *Open PR* button.
    DISMISSED = "dismissed"
    #: Approved: the app is pushing and opening it.
    OPENING = "opening"
    OPEN = "open"
    #: Pushing or opening failed: *Try again*.
    FAILED = "failed"


class PrState(StrEnum):
    OPEN = "open"
    MERGED = "merged"
    CLOSED = "closed"


class CiState(StrEnum):
    PASSING = "passing"
    FAILING = "failing"
    RUNNING = "running"
    NONE = "none"


class ReviewState(StrEnum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REVIEW_REQUIRED = "review_required"


@dataclass(frozen=True, slots=True)
class PrSync:
    """What GitHub says about an open step PR (S3.7, M3-D4)."""

    state: PrState
    ci: CiState
    review: ReviewState
    #: The branch it targets on GitHub now (GitHub may have retargeted it).
    base: str
    synced_at: datetime
    merged_at: datetime | None = None


def ci_state(checks: "list[tuple[str, str | None]]") -> CiState:
    """``(status, conclusion)`` of each check → one state: any failure fails, then running."""
    if not checks:
        return CiState.NONE
    bad = {"failure", "timed_out", "cancelled", "action_required", "error"}
    if any(conclusion in bad for _, conclusion in checks):
        return CiState.FAILING
    if any(status != "completed" or conclusion is None for status, conclusion in checks):
        return CiState.RUNNING
    return CiState.PASSING


def review_state(reviews: "list[tuple[str, str]]") -> ReviewState:
    """``(author, state)`` oldest first → the latest decision per reviewer; any change
    request wins, then an approval; else review required."""
    latest: dict[str, str] = {}
    for author, state in reviews:
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[author] = state
    decisions = set(latest.values())
    if "CHANGES_REQUESTED" in decisions:
        return ReviewState.CHANGES_REQUESTED
    if "APPROVED" in decisions:
        return ReviewState.APPROVED
    return ReviewState.REVIEW_REQUIRED


@dataclass(frozen=True, slots=True)
class Commit:
    sha: str
    subject: str


@dataclass(frozen=True, slots=True)
class PullRequestProposal:
    """A done step's draft PR (M3-D28): what the card shows and, once open, the PR."""

    status: PrStatus
    title: str
    body: str
    #: The branch it targets: the previous step's (stacked, M3-D2) or the repo's base.
    base: str
    head: str
    diff_stat: str = ""
    commits: tuple[Commit, ...] = ()
    number: int | None = None
    url: str | None = None
    error: str | None = None
    opened_at: datetime | None = None
    #: GitHub's view of it, once open (S3.7).
    sync: PrSync | None = None
    #: The branch was rewritten (a rebase, M3-D33): pushing it needs force-with-lease, and
    #: the card says so.
    rewritten: bool = False

    @property
    def merged(self) -> bool:
        return self.sync is not None and self.sync.state is PrState.MERGED

    @property
    def closed(self) -> bool:
        return self.sync is not None and self.sync.state is PrState.CLOSED

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise InvalidValue("a pull request needs a title")
        if len(self.title) > MAX_PR_TITLE:
            raise InvalidValue(f"a PR title has at most {MAX_PR_TITLE} characters")
        if len(self.body) > MAX_PR_BODY:
            raise InvalidValue(f"a PR body has at most {MAX_PR_BODY} characters")


def pr_title(text: str) -> str:
    return " ".join(text.split())[:MAX_PR_TITLE]
