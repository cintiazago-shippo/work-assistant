"""SQLAlchemy adapters for hypotheses, timeline entries and investigator runs (S6.3)."""

from dataclasses import asdict
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from work_assistant.modules.incidents.domain.hypotheses import Evidence, Hypothesis, HypothesisId
from work_assistant.modules.incidents.domain.investigation import InvestigationId
from work_assistant.modules.incidents.domain.runs import (
    InvestigationRun,
    InvestigationRunId,
    ReproResult,
)
from work_assistant.modules.incidents.domain.timeline import TimelineEntry, TimelineEntryId
from work_assistant.modules.incidents.infrastructure.tables import (
    hypotheses,
    runs,
    timeline_entries,
)
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

H, E, R = hypotheses, timeline_entries, runs


def _iid(investigation_id: str) -> Any:
    return InvestigationId.parse(investigation_id).value


async def _one(session: AsyncSession, query: Select[Any], what: str) -> Any:
    row = (await session.execute(query)).mappings().one_or_none()
    if row is None:
        raise NotFound(f"{what} not found")
    return row


async def _save(session: AsyncSession, table: Any, item: Any, columns: dict[str, Any]) -> None:
    if not item.pending_events:
        return
    result = await session.execute(
        update(table)
        .where(table.c.id == item.id.value, table.c.version == item.version)
        .values(**columns, version=item.version + 1)
    )
    if result.rowcount != 1:  # type: ignore[attr-defined]
        raise ConcurrencyConflict(f"{item.id} was changed concurrently")
    item.version += 1


# --- hypotheses ---------------------------------------------------------------------------


def _h_columns(x: Hypothesis) -> dict[str, Any]:
    return {
        "investigation_id": _iid(x.investigation_id),
        "statement": x.statement,
        "confidence": x.confidence,
        "evidence": [{"text": e.text, "signal_id": e.signal_id, "url": e.url} for e in x.evidence],
        "next_check": x.next_check,
        "status": x.status,
        "added_by": x.added_by,
        "run": x.run,
        "updated_by_run": x.updated_by_run,
        "edited": x.edited,
        "created_at": x.created_at,
        "updated_at": x.updated_at,
    }


def _h(row: Any) -> Hypothesis:
    return Hypothesis(
        HypothesisId(row["id"]),
        investigation_id=str(InvestigationId(row["investigation_id"])),
        statement=row["statement"],
        confidence=row["confidence"],
        evidence=tuple(
            Evidence(e["text"], e.get("signal_id"), e.get("url")) for e in row["evidence"]
        ),
        next_check=row["next_check"],
        status=row["status"],
        added_by=row["added_by"],
        run=row["run"],
        updated_by_run=row["updated_by_run"],
        edited=row["edited"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        version=row["version"],
    )


class SqlHypothesisRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: Hypothesis) -> None:
        item.version = 1
        await self._session.execute(
            insert(H).values(id=item.id.value, **_h_columns(item), version=1)
        )
        self._uow.track(item)

    async def get(self, hypothesis_id: HypothesisId) -> Hypothesis:
        item = _h(
            await _one(
                self._session, select(H).where(H.c.id == hypothesis_id.value), str(hypothesis_id)
            )
        )
        self._uow.track(item)
        return item

    async def save(self, item: Hypothesis) -> None:
        await _save(self._session, H, item, _h_columns(item))

    async def for_investigation(self, investigation_id: str) -> list[Hypothesis]:
        query = select(H).where(H.c.investigation_id == _iid(investigation_id))
        items = [_h(row) for row in (await self._session.execute(query)).mappings()]
        for item in items:
            self._uow.track(item)
        return items

    async def count(self, investigation_id: str) -> int:
        query = select(func.count()).where(H.c.investigation_id == _iid(investigation_id))
        return int((await self._session.execute(query)).scalar() or 0)


# --- timeline -----------------------------------------------------------------------------


def _e_columns(x: TimelineEntry) -> dict[str, Any]:
    return {
        "investigation_id": _iid(x.investigation_id),
        "at": x.at,
        "what": x.what,
        "kind": x.kind,
        "url": x.url,
        "signal_id": x.signal_id,
        "source": x.source,
        "run": x.run,
        "created_at": x.created_at,
    }


def _e(row: Any) -> TimelineEntry:
    return TimelineEntry(
        TimelineEntryId(row["id"]),
        investigation_id=str(InvestigationId(row["investigation_id"])),
        at=row["at"],
        what=row["what"],
        kind=row["kind"],
        url=row["url"],
        signal_id=row["signal_id"],
        source=row["source"],
        run=row["run"],
        created_at=row["created_at"],
        version=row["version"],
    )


class SqlTimelineRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: TimelineEntry) -> None:
        item.version = 1
        await self._session.execute(
            insert(E).values(id=item.id.value, **_e_columns(item), version=1)
        )
        self._uow.track(item)

    async def get(self, entry_id: TimelineEntryId) -> TimelineEntry:
        item = _e(
            await _one(self._session, select(E).where(E.c.id == entry_id.value), str(entry_id))
        )
        self._uow.track(item)
        return item

    async def save(self, item: TimelineEntry) -> None:
        await _save(self._session, E, item, _e_columns(item))

    async def remove(self, item: TimelineEntry) -> None:
        await self._session.execute(delete(E).where(E.c.id == item.id.value))

    async def for_investigation(self, investigation_id: str) -> list[TimelineEntry]:
        query = (
            select(E)
            .where(E.c.investigation_id == _iid(investigation_id))
            .order_by(E.c.at, E.c.created_at)
        )
        return [_e(row) for row in (await self._session.execute(query)).mappings()]

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        await self._session.execute(
            delete(E).where(
                E.c.investigation_id == _iid(investigation_id),
                E.c.kind == "source",
                E.c.source == source,
            )
        )

    async def count(self, investigation_id: str) -> int:
        query = select(func.count()).where(E.c.investigation_id == _iid(investigation_id))
        return int((await self._session.execute(query)).scalar() or 0)


# --- runs ---------------------------------------------------------------------------------


def _r_columns(x: InvestigationRun) -> dict[str, Any]:
    return {
        "investigation_id": _iid(x.investigation_id),
        "number": x.number,
        "agent_run_id": x.agent_run_id,
        "repo": x.repo,
        "commit": x.commit,
        "repo_note": x.repo_note,
        "status": x.status,
        "summary": x.summary,
        "reason": x.reason,
        "cost_usd": x.cost_usd,
        "counts": x.counts,
        "started_at": x.started_at,
        "finished_at": x.finished_at,
        "profile": x.profile,
        "hypothesis_id": HypothesisId.parse(x.hypothesis_id).value if x.hypothesis_id else None,
        "branch": x.branch,
        "repro": asdict(x.repro) if x.repro else None,
    }


def _r(row: Any) -> InvestigationRun:
    return InvestigationRun(
        InvestigationRunId(row["id"]),
        investigation_id=str(InvestigationId(row["investigation_id"])),
        number=row["number"],
        agent_run_id=row["agent_run_id"],
        repo=row["repo"],
        commit=row["commit"],
        repo_note=row["repo_note"],
        status=row["status"],
        summary=row["summary"],
        reason=row["reason"],
        cost_usd=row["cost_usd"],
        counts=dict(row["counts"] or {}),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        profile=row["profile"],
        hypothesis_id=str(HypothesisId(row["hypothesis_id"])) if row["hypothesis_id"] else None,
        branch=row["branch"],
        repro=ReproResult(**row["repro"]) if row["repro"] else None,
        version=row["version"],
    )


class SqlRunRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: InvestigationRun) -> None:
        item.version = 1
        await self._session.execute(
            insert(R).values(id=item.id.value, **_r_columns(item), version=1)
        )
        self._uow.track(item)

    async def save(self, item: InvestigationRun) -> None:
        await _save(self._session, R, item, _r_columns(item))

    async def by_agent_run(self, agent_run_id: str) -> InvestigationRun | None:
        row = (
            (await self._session.execute(select(R).where(R.c.agent_run_id == agent_run_id)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        item = _r(row)
        self._uow.track(item)
        return item

    async def for_investigation(self, investigation_id: str) -> list[InvestigationRun]:
        query = (
            select(R)
            .where(R.c.investigation_id == _iid(investigation_id))
            .order_by(R.c.number.desc())
        )
        return [_r(row) for row in (await self._session.execute(query)).mappings()]
