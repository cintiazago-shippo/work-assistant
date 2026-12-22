"""SQLAlchemy adapters for this module's ports."""

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.tasks.application.ports import RepoMemory, TaskRepository
from work_assistant.modules.tasks.domain.context import (
    ContextDoc,
    ContextFile,
    ContextKind,
    FileType,
    LastRead,
)
from work_assistant.modules.tasks.domain.plan import Plan, PlanStep
from work_assistant.modules.tasks.domain.repos import RepoUse, TaskRepo
from work_assistant.modules.tasks.domain.steps import (
    CiState,
    Commit,
    PrState,
    PrStatus,
    PrSync,
    PullRequestProposal,
    ReviewState,
    StepRun,
    StepStatus,
)
from work_assistant.modules.tasks.domain.task import (
    JiraSnapshot,
    OutcomeSource,
    Task,
    TaskId,
    TaskOutcome,
    TaskStatus,
)
from work_assistant.modules.tasks.infrastructure.tables import project_repos, tasks
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.domain.values import (
    ExternalRef,
    ExternalSystem,
    Outcome,
    OutcomeKind,
    WorkItemRef,
)
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

_CLOSED = (TaskStatus.DONE.value, TaskStatus.CANCELLED.value)


class SqlTaskRepository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, task: Task) -> None:
        task.version = 1
        await self._session.execute(insert(tasks).values(**_columns(task), version=1))
        self._uow.track(task)

    async def get(self, task_id: TaskId) -> Task:
        query = select(tasks).where(tasks.c.id == task_id.value)
        row = (await self._session.execute(query)).mappings().one_or_none()
        if row is None:
            raise NotFound(f"task {task_id} not found")
        return self._track(_to_domain(row))

    async def save(self, task: Task, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != task.version:
            raise ConcurrencyConflict(
                f"task {task.id} is at version {task.version}, not {expected_version}"
            )
        if not task.pending_events:
            return  # nothing changed
        result = await self._session.execute(
            update(tasks)
            .where(tasks.c.id == task.id.value, tasks.c.version == task.version)
            .values(**_columns(task), version=task.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"task {task.id} was changed concurrently")
        task.version += 1

    async def list(self, statuses: Collection[TaskStatus] | None = None) -> list[Task]:
        query = select(tasks)
        if statuses:
            query = query.where(tasks.c.status.in_([s.value for s in statuses]))
        query = query.order_by(tasks.c.updated_at.desc(), tasks.c.id.desc())
        rows = (await self._session.execute(query)).mappings().all()
        return [self._track(_to_domain(row)) for row in rows]

    async def done_between(self, start: datetime, end: datetime) -> Sequence[Task]:
        query = (
            select(tasks)
            .where(
                tasks.c.status == TaskStatus.DONE.value,
                tasks.c.done_at >= start,
                tasks.c.done_at < end,
            )
            .order_by(tasks.c.done_at.desc())
        )
        rows = (await self._session.execute(query)).mappings().all()
        return [_to_domain(row) for row in rows]

    async def open_for_jira(self, key: str) -> Task | None:
        query = select(tasks).where(tasks.c.jira_key == key, tasks.c.status.not_in(_CLOSED))
        row = (await self._session.execute(query.limit(1))).mappings().one_or_none()
        return None if row is None else self._track(_to_domain(row))

    def _track(self, task: Task) -> Task:
        self._uow.track(task)
        return task


def _columns(task: Task) -> dict[str, Any]:
    return {
        "id": task.id.value,
        "title": task.title,
        "status": task.status.value,
        "description_md": task.description_md,
        "notes_md": task.notes_md,
        "jira_key": task.jira.key if task.jira else None,
        "jira": _jira_json(task.jira),
        "outcomes": [_outcome_json(o) for o in task.outcomes],
        "repos": [
            {"path": r.path, "name": r.name, "base_branch": r.base_branch} for r in task.repos
        ],
        "active_run_ids": list(task.active_run_ids),
        "plan": _plan_json(task.plan),
        "planner_run_id": task.planner_run_id,
        "planning_error": task.planning_error,
        "context": [_doc_json(d) for d in task.context],
        "steps": [_step_json(r) for r in task.steps],
        "step_queue": list(task.step_queue),
        "prs_synced_at": task.prs_synced_at,
        "prs_sync_error": task.prs_sync_error,
        "done_hint_dismissed": task.done_hint_dismissed,
        "cleaned_up_at": task.cleaned_up_at,
        "done_at": task.done_at,
        "origin": (
            {"module": task.origin.module, "type": task.origin.type, "id": task.origin.id}
            if task.origin
            else None
        ),
        "queue_context_ids": (
            list(task.queue_context_ids) if task.queue_context_ids is not None else None
        ),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def _doc_json(doc: ContextDoc) -> dict[str, Any]:
    file, read = doc.file, doc.last_read
    return {
        "id": doc.id,
        "kind": doc.kind.value,
        "title": doc.title,
        "url": doc.url,
        "file": {
            "name": file.name,
            "size": file.size,
            "media_type": file.media_type,
            "type": file.type.value,
        }
        if file
        else None,
        "added_at": doc.added_at.isoformat(),
        "last_read": {"at": read.at.isoformat(), "chars": read.chars} if read else None,
    }


def _doc(data: dict[str, Any]) -> ContextDoc:
    file, read = data.get("file"), data.get("last_read")
    return ContextDoc(
        id=data["id"],
        kind=ContextKind(data["kind"]),
        title=data["title"],
        url=data.get("url"),
        file=ContextFile(file["name"], file["size"], file["media_type"], FileType(file["type"]))
        if file
        else None,
        added_at=datetime.fromisoformat(data["added_at"]),
        last_read=LastRead(datetime.fromisoformat(read["at"]), read["chars"]) if read else None,
    )


def _plan_json(plan: Plan | None) -> dict[str, Any] | None:
    if plan is None:
        return None
    return {
        "version": plan.version,
        "summary": plan.summary,
        "spec_md": plan.spec_md,
        "acceptance_criteria": list(plan.acceptance_criteria),
        "risks": list(plan.risks),
        "steps": [
            {
                "n": s.n,
                "title": s.title,
                "description_md": s.description_md,
                "acceptance_criteria": list(s.acceptance_criteria),
                "repo_path": s.repo_path,
                "files": list(s.files),
            }
            for s in plan.steps
        ],
        "source": plan.source,
        "created_at": plan.created_at.isoformat(),
        "approved_at": plan.approved_at.isoformat() if plan.approved_at else None,
        "checked": list(plan.checked),
    }


def _when(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _step_json(run: StepRun) -> dict[str, Any]:
    return {
        "n": run.n,
        "branch": run.branch,
        "start_point": run.start_point,
        "status": run.status.value,
        "run_ids": list(run.run_ids),
        "started_at": _when(run.started_at),
        "finished_at": _when(run.finished_at),
        "cost_usd": run.cost_usd,
        "summary": run.summary,
        "reason": run.reason,
        "pr": _pr_json(run.pr) if run.pr else None,
    }


def _pr_json(pr: PullRequestProposal) -> dict[str, Any]:
    return {
        "status": pr.status.value,
        "title": pr.title,
        "body": pr.body,
        "base": pr.base,
        "head": pr.head,
        "diff_stat": pr.diff_stat,
        "commits": [{"sha": c.sha, "subject": c.subject} for c in pr.commits],
        "number": pr.number,
        "url": pr.url,
        "error": pr.error,
        "opened_at": _when(pr.opened_at),
        "rewritten": pr.rewritten,
        "sync": _sync_json(pr.sync) if pr.sync else None,
    }


def _sync_json(sync: PrSync) -> dict[str, Any]:
    return {
        "state": sync.state.value,
        "ci": sync.ci.value,
        "review": sync.review.value,
        "base": sync.base,
        "synced_at": sync.synced_at.isoformat(),
        "merged_at": _when(sync.merged_at),
    }


def _sync(data: dict[str, Any]) -> PrSync:
    merged = data.get("merged_at")
    return PrSync(
        state=PrState(data["state"]),
        ci=CiState(data["ci"]),
        review=ReviewState(data["review"]),
        base=data["base"],
        synced_at=datetime.fromisoformat(data["synced_at"]),
        merged_at=datetime.fromisoformat(merged) if merged else None,
    )


def _pr(data: dict[str, Any]) -> PullRequestProposal:
    opened = data.get("opened_at")
    return PullRequestProposal(
        status=PrStatus(data["status"]),
        title=data["title"],
        body=data.get("body") or "",
        base=data["base"],
        head=data["head"],
        diff_stat=data.get("diff_stat") or "",
        commits=tuple(Commit(c["sha"], c["subject"]) for c in data.get("commits") or ()),
        number=data.get("number"),
        url=data.get("url"),
        error=data.get("error"),
        opened_at=datetime.fromisoformat(opened) if opened else None,
        rewritten=bool(data.get("rewritten")),
        sync=_sync(data["sync"]) if data.get("sync") else None,
    )


def _step(data: dict[str, Any]) -> StepRun:
    started, finished = data.get("started_at"), data.get("finished_at")
    return StepRun(
        n=data["n"],
        branch=data["branch"],
        start_point=data.get("start_point"),
        status=StepStatus(data["status"]),
        run_ids=tuple(data.get("run_ids") or ()),
        started_at=datetime.fromisoformat(started) if started else None,
        finished_at=datetime.fromisoformat(finished) if finished else None,
        cost_usd=float(data.get("cost_usd") or 0.0),
        summary=data.get("summary"),
        reason=data.get("reason"),
        pr=_pr(data["pr"]) if data.get("pr") else None,
    )


def _plan(data: dict[str, Any] | None) -> Plan | None:
    if data is None:
        return None
    approved = data.get("approved_at")
    return Plan(
        version=data["version"],
        summary=data["summary"],
        spec_md=data["spec_md"],
        acceptance_criteria=tuple(data["acceptance_criteria"]),
        risks=tuple(data["risks"]),
        steps=tuple(
            PlanStep(
                n=s["n"],
                title=s["title"],
                description_md=s["description_md"],
                acceptance_criteria=tuple(s["acceptance_criteria"]),
                repo_path=s["repo_path"],
                files=tuple(s["files"]),
            )
            for s in data["steps"]
        ),
        source=data["source"],
        created_at=datetime.fromisoformat(data["created_at"]),
        approved_at=datetime.fromisoformat(approved) if approved else None,
        checked=tuple(data.get("checked") or ()),
    )


def _jira_json(jira: JiraSnapshot | None) -> dict[str, Any] | None:
    if jira is None:
        return None
    return {
        "key": jira.key,
        "url": jira.url,
        "status": jira.status,
        "issue_type": jira.issue_type,
        "priority": jira.priority,
        "project": jira.project,
        "parent_key": jira.parent_key,
        "labels": list(jira.labels),
        "components": list(jira.components),
    }


def _outcome_json(item: TaskOutcome) -> dict[str, Any]:
    outcome = item.outcome
    return {
        "id": item.id,
        "kind": outcome.kind.value,
        "title": outcome.title,
        "url": outcome.ref.url if outcome.ref else None,
        "system": outcome.ref.system.value if outcome.ref else None,
        "content_md": outcome.content_md,
        "source": item.source.value,
        "run_id": item.run_id,
        "step": item.step,
        "created_at": outcome.created_at.isoformat(),
    }


def _outcome(data: dict[str, Any]) -> TaskOutcome:
    url = data.get("url")
    ref = ExternalRef(ExternalSystem(data.get("system") or "url"), url, url) if url else None
    return TaskOutcome(
        id=data["id"],
        outcome=Outcome(
            OutcomeKind(data["kind"]),
            data["title"],
            datetime.fromisoformat(data["created_at"]),
            ref,
            data.get("content_md"),
        ),
        source=OutcomeSource(data.get("source") or "me"),
        run_id=data.get("run_id"),
        step=data.get("step"),
    )


def _to_domain(row: Any) -> Task:
    jira = row["jira"]
    return Task(
        TaskId(row["id"]),
        title=row["title"],
        status=TaskStatus(row["status"]),
        description_md=row["description_md"],
        notes_md=row["notes_md"],
        jira=JiraSnapshot(
            key=jira["key"],
            url=jira["url"],
            status=jira.get("status"),
            issue_type=jira.get("issue_type"),
            priority=jira.get("priority"),
            project=jira.get("project"),
            parent_key=jira.get("parent_key"),
            labels=tuple(jira.get("labels") or ()),
            components=tuple(jira.get("components") or ()),
        )
        if jira
        else None,
        outcomes=tuple(_outcome(o) for o in row["outcomes"]),
        repos=tuple(TaskRepo(r["path"], r["name"], r["base_branch"]) for r in row["repos"]),
        active_run_ids=tuple(row["active_run_ids"]),
        plan=_plan(row["plan"]),
        planner_run_id=row["planner_run_id"],
        planning_error=row["planning_error"],
        context=tuple(_doc(d) for d in row["context"]),
        steps=tuple(_step(s) for s in row["steps"]),
        step_queue=tuple(row["step_queue"]),
        prs_synced_at=row["prs_synced_at"],
        prs_sync_error=row["prs_sync_error"],
        done_hint_dismissed=row["done_hint_dismissed"],
        cleaned_up_at=row["cleaned_up_at"],
        done_at=row["done_at"],
        origin=(
            WorkItemRef(row["origin"]["module"], row["origin"]["type"], row["origin"]["id"])
            if row["origin"]
            else None
        ),
        queue_context_ids=(
            tuple(row["queue_context_ids"]) if row["queue_context_ids"] is not None else None
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        version=row["version"],
    )


class SqlRepoMemory:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def uses(self, project: str) -> dict[str, RepoUse]:
        query = select(project_repos).where(project_repos.c.project == project)
        rows = (await self._session.execute(query)).mappings().all()
        return {row["path"]: RepoUse(row["uses"], row["last_used_at"]) for row in rows}

    async def record(self, project: str, paths: Sequence[str], at: datetime) -> None:
        if not paths:
            return
        statement = pg_insert(project_repos).values(
            [{"project": project, "path": p, "uses": 1, "last_used_at": at} for p in paths]
        )
        await self._session.execute(
            statement.on_conflict_do_update(
                index_elements=["project", "path"],
                set_={
                    "uses": project_repos.c.uses + 1,
                    "last_used_at": statement.excluded.last_used_at,
                },
            )
        )


class SqlTasksUnitOfWork(SqlAlchemyUnitOfWork):
    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed=on_committed)

    @property
    def tasks(self) -> TaskRepository:
        return SqlTaskRepository(self.session, self)

    @property
    def repo_memory(self) -> RepoMemory:
        return SqlRepoMemory(self.session)
