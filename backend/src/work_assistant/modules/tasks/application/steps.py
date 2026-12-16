"""Plan steps at work (F3 TSK-FR-04, 05, 08, S3.5): start a step's implementer, *Start all*
one after another (M3-D24), follow-ups (M3-D25), and step status from the agents' events."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

import structlog

from work_assistant.modules.tasks.application.ports import (
    AgentRuns,
    FinishedRun,
    PullRequests,
    RunContext,
    TasksUnitOfWork,
)
from work_assistant.modules.tasks.application.use_cases import TaskView
from work_assistant.modules.tasks.domain.plan import repo_folders
from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.modules.tasks.domain.steps import (
    PrStatus,
    PullRequestProposal,
    StepStatus,
    pr_title,
)
from work_assistant.modules.tasks.domain.task import Task, TaskId
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidValue,
    InvariantViolation,
)

log = structlog.get_logger(__name__)

type UowFactory = Callable[[], TasksUnitOfWork]
type ContextBuilder = Callable[[Task, Sequence[str] | None], Awaitable[RunContext | None]]

MAX_FOLLOW_UP = 10_000


@dataclass(frozen=True)
class StartStep:
    task_id: str
    n: int
    #: Context documents for this run (M3-D20); ``None``: all of the task's.
    context_ids: Sequence[str] | None = None


@dataclass(frozen=True)
class StartAllSteps:
    task_id: str
    context_ids: Sequence[str] | None = None


@dataclass(frozen=True)
class FollowUpStep:
    task_id: str
    n: int
    text: str
    #: For a finished step: the documents its continuing run gets (M3-D25).
    context_ids: Sequence[str] | None = None


@dataclass(frozen=True)
class OpenPullRequest:
    """I approved this one draft PR (M3-D28), with the title and body as I left them."""

    task_id: str
    n: int
    title: str
    body: str


@dataclass(frozen=True)
class TickCriterion:
    task_id: str
    index: int
    checked: bool


def implementer_instructions(task: Task, n: int, branch: str, start_point: str | None) -> str:
    """What the implementer gets for step ``n`` (the profile's prompt adds how to work)."""
    plan = task.plan
    if plan is None:
        raise InvariantViolation("there is no plan", code="TASK_NO_PLAN")
    step = plan.steps[n - 1]
    repo = next((r for r in task.repos if r.path == step.repo_path), None)
    folders = dict(zip((r.path for r in task.repos), repo_folders(task.repos), strict=True))
    base = repo.base_branch if repo and repo.base_branch else "the default branch"
    lines = ["## The task", ""]
    if task.jira:
        lines.append(f"Jira ticket {task.jira.key}: {task.title}")
    else:
        lines.append(f"Title: {task.title}")
    lines += ["", task.description_md or "(no description)"]
    if task.notes_md:
        lines += ["", "### My notes", "", task.notes_md]
    lines += ["", f"## The approved plan (version {plan.version})", ""]
    lines += [plan.summary, ""] if plan.summary else []
    for s in plan.steps:
        mark = "→" if s.n == n else " "
        lines.append(f"{mark} {s.n}. [{folders.get(s.repo_path, s.repo_path)}] {s.title}")
    if plan.spec_md:
        lines += ["", "### Approach", "", plan.spec_md]
    if plan.acceptance_criteria:
        lines += ["", "### Acceptance criteria for the whole task", ""]
        lines += [f"- {c}" for c in plan.acceptance_criteria]
    lines += [
        "",
        f"## Your step: {n}. {step.title}",
        "",
        step.description_md or "(no description)",
    ]
    if step.acceptance_criteria:
        lines += ["", "Done when:"] + [f"- {c}" for c in step.acceptance_criteria]
    if step.files:
        lines += ["", "Files likely touched: " + ", ".join(step.files)]
    start = f"step {_step_of(task, start_point)}'s branch {start_point}" if start_point else base
    lines += [
        "",
        "## Where",
        "",
        f"Repository {folders.get(step.repo_path, step.repo_path)} ({step.repo_path}), "
        f"branch {branch}, made from {start}. Its pull request will target "
        f"{start_point or base}.",
    ]
    return "\n".join(lines)


def _step_of(task: Task, branch: str) -> int | str:
    return next((s.n for s in task.steps if s.branch == branch), "?")


class StepsService:
    def __init__(
        self,
        uow: UowFactory,
        clock: Clock,
        runs: AgentRuns,
        context: ContextBuilder,
        prs: PullRequests,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._runs = runs
        self._context = context
        self._prs = prs

    # ------------------------------------------------------------------ commands

    async def start(self, cmd: StartStep) -> TaskView:
        await self._start(cmd.task_id, cmd.n, cmd.context_ids)
        return await self._view(cmd.task_id)

    async def start_all(self, cmd: StartAllSteps) -> TaskView:
        task_id = TaskId.parse(cmd.task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(task_id)
            first = task.queue_steps(cmd.context_ids, self._clock.now())
            await uow.tasks.save(task)
            await uow.commit()
        try:
            await self._start(cmd.task_id, first, cmd.context_ids)
        except Exception as error:
            await self._stop(cmd.task_id, f"step {first} couldn't start: {_why(error)}")
            raise
        return await self._view(cmd.task_id)

    async def stop(self, task_id: str) -> TaskView:
        await self._stop(task_id, "the remaining steps won't start")
        return await self._view(task_id)

    async def follow_up(self, cmd: FollowUpStep) -> TaskView:
        text = cmd.text.strip()
        if not text or len(text) > MAX_FOLLOW_UP:
            raise InvalidValue(f"a follow-up has 1-{MAX_FOLLOW_UP} characters")
        task_id = TaskId.parse(cmd.task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(task_id)
        step = task.check_follow_up(cmd.n)
        run_id = step.run_id or ""
        if step.status.is_active:
            await self._runs.send_message(run_id, text)
            return TaskView.of(task)
        # Finished: a new run continues its conversation in its worktree (M3-D25).
        context = await self._context(task, cmd.context_ids)
        new_run = await self._runs.start_implementer(
            task_id=str(task.id),
            title=f"{task.jira_key or task.title} · step {cmd.n} · follow-up",
            instructions=text,
            repo=step_repo(task, cmd.n),
            branch=step.branch,
            start_point=step.start_point,
            context=context,
            reuse_of=run_id,
            resume=True,
        )
        await self._started(task_id, cmd.n, new_run)
        return await self._view(cmd.task_id)

    # ------------------------------------------------------------------ draft PRs (S3.6)

    async def open_pr(self, cmd: OpenPullRequest) -> TaskView:
        """Push the step's branch and open its draft PR (M3-D28). A git or gh failure leaves
        the card in *failed* with the reason, to try again."""
        task_id = TaskId.parse(cmd.task_id)
        now = self._clock.now
        opening = await self.update_task(
            task_id, lambda t: t.pr_opening(cmd.n, cmd.title, cmd.body, now())
        )
        async with self._uow() as uow:
            repo = step_repo(await uow.tasks.get(task_id), cmd.n)
        try:
            opened = await self._prs.open(
                repo.path,
                head=opening.head,
                base=opening.base,
                title=opening.title,
                body=opening.body,
                force_with_lease=opening.rewritten,
            )
        except Exception as error:
            log.info("tasks.pr_failed", task_id=cmd.task_id, step=cmd.n, error=str(error))
            reason = _why(error) if isinstance(error, DomainError) else str(error)[:300]
            await self.update_task(task_id, lambda t: t.pr_failed(cmd.n, reason, now()))
            return await self._view(cmd.task_id)
        await self.update_task(
            task_id, lambda t: t.pr_opened(cmd.n, opened.number, opened.url, now())
        )
        return await self._view(cmd.task_id)

    async def dismiss_pr(self, task_id: str, n: int) -> TaskView:
        await self.update_task(TaskId.parse(task_id), lambda t: t.dismiss_pr(n, self._clock.now()))
        return await self._view(task_id)

    async def propose_pr(self, task_id: str, n: int) -> TaskView:
        """*Open PR* on a done step: the card again, with its branch's changes read again."""
        proposed = await self._propose(task_id, n, None)
        if not proposed:
            raise InvariantViolation(
                f"step {n}'s branch has no commits to open a PR for", code="NO_CHANGES"
            )
        return await self._view(task_id)

    async def _propose(self, task_id: str, n: int, output: dict[str, object] | None) -> bool:
        parsed = TaskId.parse(task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(parsed)
        step = task.step_run(n)
        if step is None or step.status is not StepStatus.DONE or task.plan is None:
            return False
        repo = step_repo(task, n)
        earlier = step.pr
        # An open PR keeps the base it has on GitHub now (it may have been retargeted).
        base = (
            (earlier.base if earlier and earlier.number else None)
            or step.start_point
            or repo.base_branch
            or await self._prs.default_branch(repo.path)
        )
        changes = await self._prs.changes(repo.path, step.branch, base)
        if not changes.commits:
            return False
        rewritten = bool(earlier and earlier.number) and await self._prs.rewritten(
            repo.path, step.branch
        )
        step_title = task.plan.steps[n - 1].title
        title = _text(output, "pr_title") or (earlier.title if earlier else "")
        body = _text(output, "pr_body") or (earlier.body if earlier else "")
        proposal = PullRequestProposal(
            status=PrStatus.PROPOSED,
            title=pr_title(title or f"{task.jira_key or task.title}: {step_title}"),
            body=body or (step.summary or ""),
            base=base,
            head=step.branch,
            diff_stat=changes.diff_stat,
            commits=changes.commits,
            sync=earlier.sync if earlier else None,
            rewritten=rewritten,
        )
        await self.update_task(parsed, lambda t: t.propose_pr(n, proposal, self._clock.now()))
        return True

    async def tick(self, cmd: TickCriterion) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
            task.tick_criterion(cmd.index, cmd.checked, self._clock.now())
            await uow.tasks.save(task)
            await uow.commit()
        return TaskView.of(task)

    # ------------------------------------------------------------------ agents' events

    async def run_status_changed(self, task_id: str, run_id: str, *, waiting: bool) -> None:
        await self.update_task(
            TaskId.parse(task_id),
            lambda t: t.step_waiting(run_id, waiting, self._clock.now()),
        )

    async def run_finished(self, task_id: str, run_id: str) -> bool:
        """A step's run ended: the step's status, then the next step of a *Start all*
        chain. ``False`` when ``run_id`` isn't one of the task's step runs."""
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(task_id))
        if task.step_for_run(run_id) is None:
            return False
        if run_id not in task.active_run_ids:
            return True  # already handled
        state = await self._runs.finished(run_id)
        if not state.finished:
            return True
        await self._finish(task_id, run_id, state)
        return True

    # ------------------------------------------------------------------ internals

    async def _start(self, task_id: str, n: int, context_ids: Sequence[str] | None) -> None:
        parsed = TaskId.parse(task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(parsed)
        branch, start_point = task.check_can_start_step(n)
        previous = task.step_run(n)
        context = await self._context(task, context_ids)
        title = (task.plan.steps[n - 1].title if task.plan else "") or task.title
        instructions = implementer_instructions(task, n, branch, start_point)
        repo = step_repo(task, n)

        async def start(reuse_of: str | None) -> str:
            return await self._runs.start_implementer(
                task_id=str(task.id),
                title=f"{task.jira_key or task.title} · step {n} · {title}",
                instructions=instructions,
                repo=repo,
                branch=branch,
                start_point=start_point,
                context=context,
                reuse_of=reuse_of,
            )

        reuse = previous.run_id if previous is not None else None
        try:
            # Run again: in the step's worktree, a new conversation (its commits stay).
            run_id = await start(reuse)
        except InvariantViolation as error:
            if reuse is None or error.code != "WORKSPACE_GONE":
                raise
            # The worktree was removed: a new one on the step's branch, as it is.
            run_id = await start(None)
        await self._started(parsed, n, run_id)

    async def update_task[T](self, task_id: TaskId, change: Callable[[Task], T]) -> T:
        """Load, change and save the task; again on a concurrent change (a run's end can be
        handled by its event and by the catch-up after starting it at the same time)."""
        for attempt in range(3):
            try:
                async with self._uow() as uow:
                    task = await uow.tasks.get(task_id)
                    result = change(task)
                    await uow.tasks.save(task)
                    await uow.commit()
                    return result
            except ConcurrencyConflict:
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")

    async def _started(self, task_id: TaskId, n: int, run_id: str) -> None:
        await self.update_task(task_id, lambda t: t.step_started(n, run_id, self._clock.now()))
        # A quick run may have ended before the task knew it was its run.
        state = await self._runs.finished(run_id)
        if state.finished:
            await self._finish(str(task_id), run_id, state)

    async def _finish(self, task_id: str, run_id: str, state: FinishedRun) -> None:
        if state.succeeded:
            status = StepStatus.DONE
        elif state.cancelled:
            status = StepStatus.CANCELLED
        else:
            status = StepStatus.FAILED

        summary = _text(state.output, "summary") or state.summary
        done_step: list[int] = []

        def finish(task: Task) -> tuple[int | None, tuple[str, ...] | None]:
            context_ids = task.queue_context_ids
            step = task.step_for_run(run_id)
            was_active = run_id in task.active_run_ids
            next_step = task.step_run_finished(
                run_id,
                self._clock.now(),
                status=status,
                cost_usd=state.cost_usd,
                summary=summary,
                reason=None if state.succeeded else state.reason,
            )
            if step is not None and was_active and step.run_id == run_id and state.succeeded:
                done_step.append(step.n)
            return next_step, context_ids

        next_step, context_ids = await self.update_task(TaskId.parse(task_id), finish)
        if done_step:
            # The draft PR card (M3-D29); a problem reading the branch only skips the card.
            try:
                await self._propose(task_id, done_step[-1], state.output)
            except Exception as error:
                log.info("tasks.pr_proposal_skipped", task_id=task_id, error=str(error))
        if next_step is None:
            return
        try:
            await self._start(task_id, next_step, context_ids)
        except Exception as error:
            log.info("tasks.chain_stopped", task_id=task_id, step=next_step, error=str(error))
            await self._stop(task_id, f"step {next_step} couldn't start: {_why(error)}")

    async def _stop(self, task_id: str, reason: str) -> None:
        await self.update_task(
            TaskId.parse(task_id), lambda t: t.stop_queue(self._clock.now(), reason)
        )

    async def _view(self, task_id: str) -> TaskView:
        async with self._uow() as uow:
            return TaskView.of(await uow.tasks.get(TaskId.parse(task_id)))


def step_repo(task: Task, n: int) -> TaskRepo:
    plan = task.plan
    path = plan.steps[n - 1].repo_path if plan else ""
    for repo in task.repos:
        if repo.path == path:
            return repo
    raise InvariantViolation(
        f"step {n}'s repository isn't on the task any more: add it back", code="STEP_NO_REPO"
    )


def _text(data: dict[str, object] | None, key: str) -> str:
    value = (data or {}).get(key)
    return value.strip() if isinstance(value, str) else ""


def _why(error: Exception) -> str:
    return str(error) if isinstance(error, DomainError) else "unexpected error"
