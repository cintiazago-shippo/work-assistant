"""SQLAlchemy adapters for the agents ports."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, func, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.platform.agents.application.ports import (
    RunEvent,
    RunLog,
    RunRepository,
)
from work_assistant.platform.agents.domain.profile import RunLimits, WorkspaceKind
from work_assistant.platform.agents.domain.run import (
    AgentRun,
    AgentRunId,
    Approval,
    ApprovalDecision,
    RepoRef,
    RunDocument,
    RunStatus,
    Workspace,
)
from work_assistant.platform.agents.infrastructure.tables import run_events, runs
from work_assistant.shared_kernel.application.pagination import (
    Page,
    PageRequest,
    decode_cursor,
    encode_cursor,
)
from work_assistant.shared_kernel.application.ports import JsonValue
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue, NotFound
from work_assistant.shared_kernel.domain.values import WorkItemRef
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


class SqlRunRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, run: AgentRun) -> None:
        run.version = 1
        await self._session.execute(insert(runs).values(id=run.id.value, **_columns(run)))
        self._uow.track(run)

    async def get(self, run_id: AgentRunId) -> AgentRun:
        query = select(runs).where(runs.c.id == run_id.value)
        row = (await self._session.execute(query)).mappings().one_or_none()
        if row is None:
            raise NotFound(f"agent run {run_id} not found")
        return self._track(_to_domain(row))

    async def save(self, run: AgentRun, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != run.version:
            raise ConcurrencyConflict(f"run {run.id} is at version {run.version}")
        result = await self._session.execute(
            update(runs)
            .where(runs.c.id == run.id.value, runs.c.version == run.version)
            .values(**{**_columns(run), "version": run.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"run {run.id} was changed concurrently")
        run.version += 1

    async def costs_by_owner(
        self, module: str, owner_ids: Sequence[str]
    ) -> dict[str, tuple[int, float]]:
        if not owner_ids:
            return {}
        owner_id = runs.c.owner["id"].astext
        query = (
            select(owner_id, func.count(), func.coalesce(func.sum(runs.c.cost_usd), 0.0))
            .where(runs.c.owner["module"].astext == module, owner_id.in_(list(owner_ids)))
            .group_by(owner_id)
        )
        rows = (await self._session.execute(query)).all()
        return {str(r[0]): (int(r[1]), float(r[2])) for r in rows}

    async def page(self, statuses: Sequence[RunStatus], page: PageRequest) -> Page[AgentRun]:
        query = select(runs)
        if statuses:
            query = query.where(runs.c.status.in_([s.value for s in statuses]))
        if page.cursor is not None:
            position = decode_cursor(page.cursor)
            try:
                at, last = datetime.fromisoformat(position["at"]), UUID(position["id"])
            except (KeyError, TypeError, ValueError) as exc:
                raise InvalidValue("invalid cursor") from exc
            query = query.where(tuple_(runs.c.created_at, runs.c.id) < tuple_(at, last))
        query = query.order_by(runs.c.created_at.desc(), runs.c.id.desc()).limit(page.limit + 1)
        rows = (await self._session.execute(query)).mappings().all()
        items = [self._track(_to_domain(r)) for r in rows[: page.limit]]
        cursor = None
        if len(rows) > page.limit:
            last_run = items[-1]
            cursor = encode_cursor(
                {"at": last_run.created_at.isoformat(), "id": str(last_run.id.value)}
            )
        return Page(items, cursor)

    async def with_status(self, statuses: Sequence[RunStatus]) -> list[AgentRun]:
        query = (
            select(runs)
            .where(runs.c.status.in_([s.value for s in statuses]))
            .order_by(runs.c.created_at, runs.c.id)
        )
        return [self._track(_to_domain(r)) for r in (await self._session.execute(query)).mappings()]

    async def cost_between(self, start: datetime, end: datetime) -> float:
        query = select(func.coalesce(func.sum(runs.c.cost_usd), 0.0)).where(
            runs.c.started_at >= start, runs.c.started_at < end
        )
        return float(await self._session.scalar(query) or 0.0)

    def _track(self, run: AgentRun) -> AgentRun:
        self._uow.track(run)
        return run


class SqlRunLog:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(
        self, run_id: AgentRunId, kind: str, payload: Mapping[str, JsonValue], at: datetime
    ) -> RunEvent:
        # The supervisor serialises appends per run; the unique (run_id, seq) is the guard.
        next_seq = (
            select(func.coalesce(func.max(run_events.c.seq), 0) + 1)
            .where(run_events.c.run_id == run_id.value)
            .scalar_subquery()
        )
        seq = await self._session.scalar(
            insert(run_events)
            .values(run_id=run_id.value, seq=next_seq, kind=kind, payload=dict(payload), at=at)
            .returning(run_events.c.seq)
        )
        return RunEvent(str(run_id), int(seq or 0), kind, dict(payload), at)

    async def after(self, run_id: AgentRunId, seq: int, limit: int) -> list[RunEvent]:
        query = (
            select(run_events)
            .where(run_events.c.run_id == run_id.value, run_events.c.seq > seq)
            .order_by(run_events.c.seq)
            .limit(limit)
        )
        return [
            RunEvent(str(run_id), r["seq"], r["kind"], r["payload"], r["at"])
            for r in (await self._session.execute(query)).mappings()
        ]


def _columns(run: AgentRun) -> dict[str, Any]:
    owner = run.owner
    ws = run.workspace
    return {
        "profile": run.profile,
        "title": run.title,
        "instructions": run.instructions,
        "owner": {"module": owner.module, "type": owner.type, "id": owner.id} if owner else None,
        "workspace": {
            "kind": ws.kind.value,
            "repo_path": ws.repo_path,
            "base_branch": ws.base_branch,
            "branch": ws.branch,
            "path": ws.path,
            "extra_repos": [{"path": r.path, "base_branch": r.base_branch} for r in ws.extra_repos],
            "start_point": ws.start_point,
        },
        "limits": {
            "max_turns": run.limits.max_turns,
            "max_cost_usd": run.limits.max_cost_usd,
            "timeout_min": run.limits.timeout_min,
        },
        "status": run.status.value,
        "status_reason": run.status_reason,
        "approvals": [
            {
                "id": a.id,
                "action": a.action,
                "reason": a.reason,
                "tool": a.tool,
                "detail": a.detail,
                "requested_at": a.requested_at.isoformat(),
                "decision": a.decision.value if a.decision else None,
                "note": a.note,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
            for a in run.approvals
        ],
        "cost_usd": run.cost_usd,
        "turns": run.turns,
        "session_id": run.session_id,
        "summary": run.summary,
        "parent_id": run.parent_id.value if run.parent_id else None,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "mcp_servers": list(run.mcp_servers),
        "output": run.output,
        "context_docs": [
            {
                "file_name": d.file_name,
                "title": d.title,
                "kind": d.kind,
                "source": d.source,
                "size": d.size,
                "unit": d.unit,
            }
            for d in run.context_docs
        ],
        "continues_id": run.continues_id.value if run.continues_id else None,
        "resume_session": run.resume_session,
        "version": run.version,
    }


def _to_domain(row: RowMapping) -> AgentRun:
    ws, limits, owner = row["workspace"], row["limits"], row["owner"]
    return AgentRun(
        AgentRunId(row["id"]),
        profile=row["profile"],
        title=row["title"],
        instructions=row["instructions"],
        owner=WorkItemRef(owner["module"], owner["type"], owner["id"]) if owner else None,
        workspace=Workspace(
            WorkspaceKind(ws["kind"]),
            repo_path=ws["repo_path"],
            base_branch=ws["base_branch"],
            branch=ws["branch"],
            path=ws["path"],
            extra_repos=tuple(
                RepoRef(r["path"], r.get("base_branch")) for r in ws.get("extra_repos", [])
            ),
            start_point=ws.get("start_point"),
        ),
        limits=RunLimits(**limits),
        status=RunStatus(row["status"]),
        status_reason=row["status_reason"],
        approvals=[
            Approval(
                id=a["id"],
                action=a["action"],
                reason=a["reason"],
                tool=a["tool"],
                detail=a["detail"],
                requested_at=datetime.fromisoformat(a["requested_at"]),
                decision=ApprovalDecision(a["decision"]) if a["decision"] else None,
                note=a["note"],
                decided_at=datetime.fromisoformat(a["decided_at"]) if a["decided_at"] else None,
            )
            for a in row["approvals"]
        ],
        cost_usd=row["cost_usd"],
        turns=row["turns"],
        session_id=row["session_id"],
        summary=row["summary"],
        parent_id=AgentRunId(row["parent_id"]) if row["parent_id"] else None,
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        mcp_servers=tuple(row["mcp_servers"]),
        output=row["output"],
        context_docs=tuple(RunDocument(**d) for d in row["context_docs"]),
        continues_id=AgentRunId(row["continues_id"]) if row["continues_id"] else None,
        resume_session=row["resume_session"],
        version=row["version"],
    )


class SqlAgentsUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``AgentsUnitOfWork``."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def runs(self) -> RunRepository:
        return SqlRunRepository(self.session, self)

    @property
    def log(self) -> RunLog:
        return SqlRunLog(self.session)
