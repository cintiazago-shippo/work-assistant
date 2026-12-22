"""Resolve, the fix task and what waits for me (S6.4; INC-FR-07, F2 "Resolving", F1).

*Create fix task* turns the root cause into a Task through Tasks' ``FIX_TASKS`` facade: the
title, the root cause, the marked hypothesis's evidence and next check, and the repo the
latest run read. When the investigation came from a Jira ticket that already has an open
task, that task is linked instead (your answer Q1). The two are linked both ways; when the
task is done the investigation shows "The fix task is done — resolve?" and never resolves by
itself (P4).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.incidents.application.ports import (
    FixTaskDraft,
    FixTasks,
    IncidentsUnitOfWork,
    LocalRepos,
)
from work_assistant.modules.incidents.application.use_cases import InvestigationView
from work_assistant.modules.incidents.domain.hypotheses import Hypothesis
from work_assistant.modules.incidents.domain.investigation import (
    Investigation,
    InvestigationId,
)
from work_assistant.modules.incidents.domain.runs import InvestigationRun, by_profile, latest
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvariantViolation

MAX_TITLE = 200
#: Statuses that keep an investigation on the dashboard (P5).
LIVE = ("open", "investigating", "mitigated")
_DONE = "done"


@dataclass(frozen=True)
class ResolveInvestigation:
    id: str
    expected_version: int | None
    root_cause_md: str | None
    unknown: bool = False


@dataclass(frozen=True)
class WaitingInvestigation:
    """*Investigation ready* in Waiting for you: the investigator is done and I haven't
    marked the root cause yet."""

    id: str
    number: int
    title: str
    severity: str
    hypotheses: int
    finished_at: datetime


def fix_task_title(item: Investigation) -> str:
    return f"Fix: {item.title}"[:MAX_TITLE]


def failing_test_md(run: InvestigationRun) -> str:
    """The reproducer's test, for the fix task (S6.5 P7)."""
    r = run.repro
    if r is None:
        return ""
    return "\n".join(
        [
            f"- Branch: `{run.branch}`"
            + (f" at `{run.commit[:12]}`" if run.commit else "")
            + " (local, not pushed)",
            f"- Test: `{r.test_path}::{r.test_name}`",
            f"- Run: `{r.test_command}`",
            f"- Fails with: {r.failure}",
        ]
    )


def fix_task_description(
    item: Investigation, marked: Hypothesis | None, repro: InvestigationRun | None = None
) -> str:
    """Markdown for the task: the root cause, then what backs it."""
    parts = ["## Root cause", "", (item.root_cause_md or "").strip()]
    if marked is not None:
        if marked.evidence:
            parts += ["", "## Evidence", ""]
            for e in marked.evidence:
                parts.append(f"- [{e.text}]({e.url})" if e.url else f"- {e.text}")
        if marked.next_check:
            parts += ["", "## Next check", "", marked.next_check]
    if repro is not None and repro.repro is not None:
        parts += ["", "## Failing test", "", failing_test_md(repro)]
    parts += ["", f"From investigation #{item.number}"]
    return "\n".join(parts)


class FixTaskHandler:
    def __init__(
        self,
        uow: Callable[[], IncidentsUnitOfWork],
        clock: Clock,
        tasks: FixTasks,
        repos: LocalRepos,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._tasks = tasks
        self._repos = repos

    async def resolve(self, cmd: ResolveInvestigation) -> InvestigationView:
        """The Resolve dialog: the root cause (prefilled) or "Root cause unknown"."""
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(cmd.id))
            item.resolve(at=self._clock.now(), root_cause_md=cmd.root_cause_md, unknown=cmd.unknown)
            await uow.investigations.save(item, expected_version=cmd.expected_version)
            await uow.commit()
        return InvestigationView.of(item)

    async def create(self, investigation_id: str) -> InvestigationView:
        """*Create fix task*: once per investigation; a second call returns the same."""
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(investigation_id))
            if item.fix_task_id:
                return InvestigationView.of(item)
            if not item.root_cause_md or item.root_cause_unknown:
                raise InvariantViolation(
                    "a fix task needs the root cause: mark or write it first", code="NO_ROOT_CAUSE"
                )
            hypotheses = await uow.hypotheses.for_investigation(investigation_id)
            runs = await uow.runs.for_investigation(investigation_id)
        marked = next((h for h in hypotheses if str(h.id) == item.root_cause_hypothesis_id), None)
        last = latest(runs, "investigator")
        clone = None
        if last is not None and last.repo:
            clone = next((c for c in await self._repos.list() if c.name == last.repo), None)
        repro = next(
            (
                r
                for r in sorted(by_profile(runs, "reproducer"), key=lambda r: -r.number)
                if r.repro and r.repro.verdict == "fails_as_expected"
            ),
            None,
        )
        jira = next((s for s in item.sources if s.system == "jira"), None)
        ref = await self._tasks.create(
            FixTaskDraft(
                title=fix_task_title(item),
                description_md=fix_task_description(item, marked, repro),
                investigation_id=investigation_id,
                note=fix_task_description(item, marked, repro),
                jira_key=jira.key if jira else None,
                jira_url=jira.url if jira else None,
                repo=clone,
            )
        )
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(investigation_id))
            if not item.fix_task_id:
                item.link_fix_task(ref.task_id, ref.title, at=self._clock.now())
                item.fix_task_finished(ref.status == _DONE, at=self._clock.now())
                await uow.investigations.save(item)
                await uow.commit()
        return InvestigationView.of(item)

    async def task_changed(self, task_id: str) -> None:
        """Event handler (Tasks' status changes): keep the "done — resolve?" hint current."""
        async with self._uow() as uow:
            item = await uow.investigations.by_fix_task(task_id)
        if item is None:
            return
        ref = await self._tasks.status(task_id)
        if ref is None:
            return
        async with self._uow() as uow:
            item = await uow.investigations.get(item.id)
            item.fix_task_finished(ref.status == _DONE, at=self._clock.now())
            if ref.title != item.fix_task_title:
                item.fix_task_title = ref.title[:MAX_TITLE]
            await uow.investigations.save(item)
            await uow.commit()

    async def waiting(self) -> list[WaitingInvestigation]:
        """P5: latest run finished, no root cause marked, not resolved or closed, and open
        agent hypotheses to review."""
        found: list[WaitingInvestigation] = []
        async with self._uow() as uow:
            live = await uow.investigations.search(kinds=(), severities=(), statuses=LIVE)
            for item in live:
                if item.root_cause_hypothesis_id or item.root_cause_md:
                    continue
                runs = await uow.runs.for_investigation(str(item.id))
                last = latest(runs, "investigator")
                if last is None or last.status != "finished" or last.finished_at is None:
                    continue
                hypotheses = await uow.hypotheses.for_investigation(str(item.id))
                review = sum(1 for h in hypotheses if h.added_by == "agent" and h.status == "open")
                if review:
                    found.append(
                        WaitingInvestigation(
                            id=str(item.id),
                            number=item.number,
                            title=item.title,
                            severity=item.severity,
                            hypotheses=review,
                            finished_at=last.finished_at,
                        )
                    )
        found.sort(key=lambda w: w.finished_at, reverse=True)
        return found
