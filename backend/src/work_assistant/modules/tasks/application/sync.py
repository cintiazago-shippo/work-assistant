"""After the draft PRs (S3.7): their status from GitHub every 5 min (M3-D4), retargeting
and rebasing stacked PRs after a merge (M3-D32, D33), the done hint (M3-D5, D35) and the
cleanup of worktrees and merged branches (TSK-FR-14, M3-D34)."""

from collections.abc import Sequence
from dataclasses import dataclass

import structlog

from work_assistant.modules.tasks.application.ports import (
    AgentRuns,
    PullRequests,
    PullRequestStatus,
)
from work_assistant.modules.tasks.application.steps import (
    FollowUpStep,
    StepsService,
    UowFactory,
    step_repo,
)
from work_assistant.modules.tasks.application.use_cases import TaskView
from work_assistant.modules.tasks.domain.steps import PrSync
from work_assistant.modules.tasks.domain.task import Task, TaskId, TaskStatus
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import DomainError, InvariantViolation

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class RebaseStep:
    task_id: str
    n: int
    context_ids: Sequence[str] | None = None


def rebase_instructions(branch: str, base: str, earlier: str) -> str:
    return (
        f"The PR this step was stacked on ({earlier}) is merged, and this branch's PR now "
        f"targets {base}. Rebase {branch} onto origin/{base} so it only has this step's own "
        f"commits: `git fetch origin {base}` then `git rebase --onto origin/{base} {earlier} "
        f"{branch}` (or an interactive equivalent if {earlier} was squash-merged). Resolve "
        "any conflicts, run the repository's checks, and fix what fails. Don't push: the app "
        "asks me before force-pushing the rebased branch."
    )


class PrSyncService:
    def __init__(
        self,
        *,
        uow: UowFactory,
        clock: Clock,
        status: PullRequestStatus,
        prs: PullRequests,
        runs: AgentRuns,
        steps: StepsService,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._status = status
        self._prs = prs
        self._runs = runs
        self._steps = steps

    # ------------------------------------------------------------------ sync (M3-D4)

    async def sync(self, task_id: str) -> TaskView:
        """Read each open PR of the task from GitHub (job, opening the task, *Refresh*)."""
        parsed = TaskId.parse(task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(parsed)
        found: list[tuple[int, PrSync]] = []
        errors: list[str] = []
        for step in task.open_prs:
            url = step.pr.url if step.pr else None
            if not url:
                continue
            try:
                found.append((step.n, await self._status.read(url, self._clock.now())))
            except Exception as error:
                reason = str(error) if isinstance(error, DomainError) else "couldn't reach GitHub"
                log.info("tasks.pr_sync_failed", task_id=task_id, step=step.n, error=str(error))
                errors.append(reason)

        def apply(t: Task) -> None:
            for n, sync in found:
                t.pr_synced(n, sync)
            t.prs_sync_finished(self._clock.now(), errors[0] if errors else None)

        await self._steps.update_task(parsed, apply)
        return await self._view(task_id)

    async def sync_all(self, timestamp: int | None = None) -> None:
        """Job ``tasks.sync_prs`` every 5 min: tasks in review with open PRs."""
        async with self._uow() as uow:
            tasks = await uow.tasks.list([TaskStatus.IN_REVIEW])
        for task in tasks:
            if not task.open_prs:
                continue
            try:
                await self.sync(str(task.id))
            except Exception as error:  # one task can't stop the others
                log.warning("tasks.pr_sync_task_failed", task_id=str(task.id), error=str(error))

    # ------------------------------------------------------------------ after a merge

    async def retarget(self, task_id: str, n: int) -> TaskView:
        """My approval of "Retarget #124 to main?" (M3-D32): one write to GitHub."""
        parsed = TaskId.parse(task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(parsed)
        step = task.step_run(n)
        if step is None or step.pr is None or step.pr.number is None or not task.needs_retarget(n):
            raise InvariantViolation(f"step {n}'s PR doesn't need retargeting", code="NO_RETARGET")
        repo = step_repo(task, n)
        base = repo.base_branch or await self._prs.default_branch(repo.path)
        await self._prs.retarget(repo.path, step.pr.number, base)
        await self._steps.update_task(parsed, lambda t: t.pr_retargeted(n, base, self._clock.now()))
        return await self._view(task_id)

    async def rebase(self, cmd: RebaseStep) -> TaskView:
        """*Rebase onto main* (M3-D33): a follow-up to the step's implementer; the force-push
        card comes when it's done."""
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
        step = task.step_run(cmd.n)
        if step is None or step.pr is None or not task.can_rebase(cmd.n):
            raise InvariantViolation(f"step {cmd.n} doesn't need a rebase", code="NO_REBASE")
        text = rebase_instructions(step.branch, step.pr.base, step.start_point or "")
        return await self._steps.follow_up(FollowUpStep(cmd.task_id, cmd.n, text, cmd.context_ids))

    # ------------------------------------------------------------------ done and cleanup

    async def dismiss_done(self, task_id: str) -> TaskView:
        await self._steps.update_task(
            TaskId.parse(task_id), lambda t: t.dismiss_done_hint(self._clock.now())
        )
        return await self._view(task_id)

    async def cleanup(self, task_id: str) -> TaskView:
        """After I confirm (TSK-FR-14, M3-D34): the step runs' worktrees, then the local
        ``wa/…`` branches whose PR is merged (``git branch -d``). Unmerged branches stay."""
        parsed = TaskId.parse(task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(parsed)
        if any(r in task.active_run_ids for s in task.steps for r in s.run_ids):
            raise InvariantViolation("a step is running: wait for it", code="STEP_RUNNING")
        run_ids, branches = task.cleanup_targets()
        removed = 0
        for run_id in run_ids:
            try:
                removed += await self._runs.discard(run_id)
            except Exception as error:
                log.info("tasks.cleanup_worktree_failed", run_id=run_id, error=str(error))
        deleted: list[str] = []
        for step in task.steps:
            if step.branch in branches and await self._prs.delete_branch(
                step_repo(task, step.n).path, step.branch
            ):
                deleted.append(step.branch)
        await self._steps.update_task(
            parsed, lambda t: t.cleaned_up(removed, deleted, self._clock.now())
        )
        return await self._view(task_id)

    async def _view(self, task_id: str) -> TaskView:
        async with self._uow() as uow:
            return TaskView.of(await uow.tasks.get(TaskId.parse(task_id)))
