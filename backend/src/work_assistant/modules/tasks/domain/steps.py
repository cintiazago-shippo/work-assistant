"""Plan steps at work (F3 TSK-FR-04, 05, S3.5): each step runs the ``implementer`` in its
own worktree and branch, stacked on the previous step in the same repo (M3-D1, D2).

Pure Python. A ``StepRun`` is the state of one step of the approved plan: its branch, what
it started from, its agent runs (re-runs and follow-ups, oldest first) and how it is going.
"""

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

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
