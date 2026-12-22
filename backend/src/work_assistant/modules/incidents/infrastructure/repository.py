"""SQLAlchemy adapters for this module's ports."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.incidents.application.ports import (
    HypothesisRepository,
    InvestigationRepository,
    RunRepository,
    SignalRepository,
    TimelineRepository,
)
from work_assistant.modules.incidents.domain.hypotheses import HypothesisId
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.signals import Signal, SignalId
from work_assistant.modules.incidents.domain.sources import SourceRef
from work_assistant.modules.incidents.infrastructure.analysis_repository import (
    SqlHypothesisRepository,
    SqlRunRepository,
    SqlTimelineRepository,
)
from work_assistant.modules.incidents.infrastructure.tables import investigations, signals
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

T = investigations


class SqlInvestigationRepository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: Investigation) -> None:
        item.version = 1
        await self._session.execute(insert(T).values(id=item.id.value, **_columns(item), version=1))
        self._uow.track(item)

    async def get(self, item_id: InvestigationId) -> Investigation:
        row = (
            (await self._session.execute(select(T).where(T.c.id == item_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"investigation {item_id} not found")
        return self._track(_to_domain(row))

    async def save(self, item: Investigation, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != item.version:
            raise ConcurrencyConflict(
                f"investigation {item.id} is at version {item.version}, not {expected_version}"
            )
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(T)
            .where(T.c.id == item.id.value, T.c.version == item.version)
            .values(**_columns(item), version=item.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"investigation {item.id} was changed concurrently")
        item.version += 1

    async def save_source_states(self, item: Investigation) -> None:
        """Collection bookkeeping: writes only where each source's read stands, onto the stored
        row (locked), keeping its version, so an edit open in the app isn't refused (412)."""
        stored = (
            await self._session.execute(
                select(T.c.sources).where(T.c.id == item.id.value).with_for_update()
            )
        ).scalar_one_or_none()
        if stored is None:
            raise NotFound(f"investigation {item.id} not found")
        mine = {f"{s['system']}:{s['key']}": s for s in _columns(item)["sources"]}
        merged = []
        for old in stored:
            new = mine.get(f"{old['system']}:{old['key']}")
            keys = ("state", "reason", "collected_at", "took_ms")
            merged.append({**old, **{k: new[k] for k in keys}} if new else old)
        await self._session.execute(update(T).where(T.c.id == item.id.value).values(sources=merged))

    async def next_number(self) -> int:
        highest = (await self._session.execute(select(func.max(T.c.number)))).scalar()
        return int(highest or 0) + 1

    async def search(
        self, *, kinds: Sequence[str], severities: Sequence[str], statuses: Sequence[str]
    ) -> list[Investigation]:
        query = select(T)
        if kinds:
            query = query.where(T.c.kind.in_(kinds))
        if severities:
            query = query.where(T.c.severity.in_(severities))
        if statuses:
            query = query.where(T.c.status.in_(statuses))
        rows = (await self._session.execute(query.order_by(T.c.updated_at.desc()))).mappings()
        return [self._track(_to_domain(row)) for row in rows]

    async def by_fix_task(self, task_id: str) -> Investigation | None:
        row = (
            (await self._session.execute(select(T).where(T.c.fix_task_id == task_id).limit(1)))
            .mappings()
            .one_or_none()
        )
        return None if row is None else self._track(_to_domain(row))

    def _track(self, item: Investigation) -> Investigation:
        self._uow.track(item)
        return item


def _columns(x: Investigation) -> dict[str, Any]:
    return {
        "number": x.number,
        "kind": x.kind,
        "title": x.title,
        "severity": x.severity,
        "status": x.status,
        "sources": [
            {
                "system": s.system,
                "key": s.key,
                "url": s.url,
                "label": s.label,
                "detail": s.detail,
                "state": s.state,
                "reason": s.reason,
                "collected_at": s.collected_at.isoformat() if s.collected_at else None,
                "took_ms": s.took_ms,
            }
            for s in x.sources
        ],
        "notes_md": x.notes_md,
        "root_cause_md": x.root_cause_md,
        "root_cause_unknown": x.root_cause_unknown,
        "opened_at": x.opened_at,
        "updated_at": x.updated_at,
        "resolved_at": x.resolved_at,
        "closed_at": x.closed_at,
        "root_cause_hypothesis_id": (
            HypothesisId.parse(x.root_cause_hypothesis_id).value
            if x.root_cause_hypothesis_id
            else None
        ),
        "fix_task_id": x.fix_task_id,
        "fix_task_title": x.fix_task_title,
        "fix_task_done": x.fix_task_done,
    }


def _to_domain(row: Any) -> Investigation:
    return Investigation(
        InvestigationId(row["id"]),
        number=row["number"],
        kind=row["kind"],
        title=row["title"],
        severity=row["severity"],
        status=row["status"],
        sources=tuple(
            SourceRef(
                s["system"],
                s["key"],
                s["url"],
                s["label"],
                s.get("detail", ""),
                s.get("state", "pending"),
                s.get("reason"),
                datetime.fromisoformat(s["collected_at"]) if s.get("collected_at") else None,
                s.get("took_ms"),
            )
            for s in row["sources"]
        ),
        notes_md=row["notes_md"],
        root_cause_md=row["root_cause_md"],
        root_cause_unknown=row["root_cause_unknown"],
        opened_at=row["opened_at"],
        updated_at=row["updated_at"],
        resolved_at=row["resolved_at"],
        closed_at=row["closed_at"],
        root_cause_hypothesis_id=(
            str(HypothesisId(row["root_cause_hypothesis_id"]))
            if row["root_cause_hypothesis_id"]
            else None
        ),
        fix_task_id=row["fix_task_id"],
        fix_task_title=row["fix_task_title"],
        fix_task_done=row["fix_task_done"],
        version=row["version"],
    )


S = signals


class SqlSignalRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, signal: Signal) -> None:
        signal.version = 1
        await self._session.execute(
            insert(S).values(id=signal.id.value, **_signal_columns(signal), version=1)
        )
        self._uow.track(signal)

    async def get(self, signal_id: SignalId) -> Signal:
        row = (
            (await self._session.execute(select(S).where(S.c.id == signal_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"signal {signal_id} not found")
        signal = _signal(row)
        self._uow.track(signal)
        return signal

    async def save(self, signal: Signal) -> None:
        if not signal.pending_events:
            return
        result = await self._session.execute(
            update(S)
            .where(S.c.id == signal.id.value, S.c.version == signal.version)
            .values(**_signal_columns(signal), version=signal.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"signal {signal.id} was changed concurrently")
        signal.version += 1

    async def remove(self, signal: Signal) -> None:
        await self._session.execute(delete(S).where(S.c.id == signal.id.value))

    async def for_investigation(self, investigation_id: str) -> list[Signal]:
        query = (
            select(S)
            .where(S.c.investigation_id == InvestigationId.parse(investigation_id).value)
            .order_by(func.coalesce(S.c.at, S.c.created_at).desc(), S.c.id)
        )
        return [_signal(row) for row in (await self._session.execute(query)).mappings()]

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        await self._session.execute(
            delete(S).where(
                S.c.investigation_id == InvestigationId.parse(investigation_id).value,
                S.c.source == source,
                S.c.added_by == "app",
            )
        )

    async def count(self, investigation_id: str) -> int:
        query = select(func.count()).where(
            S.c.investigation_id == InvestigationId.parse(investigation_id).value
        )
        return int((await self._session.execute(query)).scalar() or 0)


def _signal_columns(x: Signal) -> dict[str, Any]:
    return {
        "investigation_id": InvestigationId.parse(x.investigation_id).value,
        "source": x.source,
        "kind": x.kind,
        "title": x.title,
        "body_md": x.body_md,
        "data": x.data,
        "url": x.url,
        "at": x.at,
        "added_by": x.added_by,
        "created_at": x.created_at,
        "updated_at": x.updated_at,
    }


def _signal(row: Any) -> Signal:
    return Signal(
        SignalId(row["id"]),
        investigation_id=str(InvestigationId(row["investigation_id"])),
        source=row["source"],
        kind=row["kind"],
        title=row["title"],
        body_md=row["body_md"],
        data=row["data"],
        url=row["url"],
        at=row["at"],
        added_by=row["added_by"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        version=row["version"],
    )


class SqlIncidentsUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``IncidentsUnitOfWork``: a transaction plus this module's repositories."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def investigations(self) -> InvestigationRepository:
        return SqlInvestigationRepository(self.session, self)

    @property
    def signals(self) -> SignalRepository:
        return SqlSignalRepository(self.session, self)

    @property
    def hypotheses(self) -> HypothesisRepository:
        return SqlHypothesisRepository(self.session, self)

    @property
    def timeline(self) -> TimelineRepository:
        return SqlTimelineRepository(self.session, self)

    @property
    def runs(self) -> RunRepository:
        return SqlRunRepository(self.session, self)
