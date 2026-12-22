"""Use cases (commands and queries). Depend only on ports and the domain."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.incidents.application.ports import IncidentsUnitOfWork
from work_assistant.modules.incidents.domain.investigation import (
    STATUSES,
    Investigation,
    InvestigationId,
)
from work_assistant.modules.incidents.domain.sources import SourceRef, parse_source
from work_assistant.shared_kernel.application.ports import Clock, JobQueue
from work_assistant.shared_kernel.domain.errors import InvalidValue

type UowFactory = Callable[[], IncidentsUnitOfWork]
#: The background job that reads an investigation's sources (S6.2).
COLLECT_JOB = "incidents.collect"


@dataclass(frozen=True)
class SourceView:
    system: str
    key: str
    url: str
    label: str
    detail: str
    state: str = "pending"
    reason: str | None = None
    collected_at: datetime | None = None

    @staticmethod
    def of(s: SourceRef) -> "SourceView":
        return SourceView(
            s.system, s.key, s.url, s.label, s.detail, s.state, s.reason, s.collected_at
        )


@dataclass(frozen=True)
class InvestigationView:
    """Read DTO returned to the interface layer."""

    id: str
    number: int
    kind: str
    title: str
    severity: str
    status: str
    sources: tuple[SourceView, ...]
    notes_md: str
    root_cause_md: str | None
    root_cause_unknown: bool
    root_cause: str | None
    root_cause_hypothesis_id: str | None
    fix_task_id: str | None
    fix_task_title: str | None
    fix_task_done: bool
    allowed_moves: tuple[str, ...]
    opened_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    version: int

    @staticmethod
    def of(x: Investigation) -> "InvestigationView":
        return InvestigationView(
            id=str(x.id),
            number=x.number,
            kind=x.kind,
            title=x.title,
            severity=x.severity,
            status=x.status,
            sources=tuple(SourceView.of(s) for s in x.sources),
            notes_md=x.notes_md,
            root_cause_md=x.root_cause_md,
            root_cause_unknown=x.root_cause_unknown,
            root_cause=x.root_cause_line,
            root_cause_hypothesis_id=x.root_cause_hypothesis_id,
            fix_task_id=x.fix_task_id,
            fix_task_title=x.fix_task_title,
            fix_task_done=x.fix_task_done,
            allowed_moves=x.allowed_moves,
            opened_at=x.opened_at,
            updated_at=x.updated_at,
            resolved_at=x.resolved_at,
            closed_at=x.closed_at,
            version=x.version,
        )


@dataclass(frozen=True)
class ParsedSource:
    source: SourceView
    #: The kind an investigation opened from it starts as.
    kind: str


def parse(link: str) -> ParsedSource:
    """What a pasted link or key is (no network): ``InvalidValue`` if none of the four."""
    source = parse_source(link)
    return ParsedSource(SourceView.of(source), "incident" if source.alerting else "bug")


@dataclass(frozen=True)
class OpenInvestigation:
    source: str | None
    title: str | None
    kind: str | None = None
    severity: str | None = None


@dataclass(frozen=True)
class EditInvestigation:
    id: str
    expected_version: int | None
    title: str | None = None
    kind: str | None = None
    severity: str | None = None
    notes_md: str | None = None
    status: str | None = None
    root_cause_md: str | None = None


@dataclass(frozen=True)
class Filters:
    kinds: Sequence[str] = ()
    severities: Sequence[str] = ()
    #: Empty = any; ``not_closed`` is expanded by the interface.
    statuses: Sequence[str] = ()


NOT_CLOSED = tuple(s for s in STATUSES if s != "closed")


class InvestigationsHandler:
    """Open, edit, list and the sources of investigations (S6.1, INC-FR-01)."""

    def __init__(self, uow: UowFactory, clock: Clock, jobs: JobQueue | None = None) -> None:
        self._uow = uow
        self._clock = clock
        self._jobs = jobs

    async def _collect(self, investigation_id: str, ref: str | None = None) -> None:
        """Read the sources in the background (S6.2)."""
        if self._jobs is not None:
            await self._jobs.enqueue(COLLECT_JOB, investigation_id=investigation_id, ref=ref)

    async def open(self, cmd: OpenInvestigation) -> InvestigationView:
        source = parse_source(cmd.source) if cmd.source and cmd.source.strip() else None
        title = (cmd.title or "").strip()
        if not title:
            if source is None:
                raise InvalidValue("a title or a link is needed")
            title = source.label  # the collection puts the source's own title (S6.2)
        async with self._uow() as uow:
            item = Investigation.open(
                number=await uow.investigations.next_number(),
                title=title,
                at=self._clock.now(),
                source=source,
                kind=cmd.kind,
                severity=cmd.severity,
            )
            await uow.investigations.add(item)
            await uow.commit()
        if source is not None:
            await self._collect(str(item.id))
        return InvestigationView.of(item)

    async def get(self, item_id: str) -> InvestigationView:
        async with self._uow() as uow:
            return InvestigationView.of(
                await uow.investigations.get(InvestigationId.parse(item_id))
            )

    async def list(self, filters: Filters) -> list[InvestigationView]:
        async with self._uow() as uow:
            found = await uow.investigations.search(
                kinds=filters.kinds, severities=filters.severities, statuses=filters.statuses
            )
        return [InvestigationView.of(x) for x in found]

    async def edit(self, cmd: EditInvestigation) -> InvestigationView:
        now = self._clock.now()
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(cmd.id))
            item.edit(
                at=now, title=cmd.title, kind=cmd.kind, severity=cmd.severity,
                notes_md=cmd.notes_md, root_cause_md=cmd.root_cause_md,
            )  # fmt: skip
            if cmd.status is not None:
                item.move(cmd.status, at=now)
            await uow.investigations.save(item, expected_version=cmd.expected_version)
            await uow.commit()
        return InvestigationView.of(item)

    async def add_source(self, item_id: str, link: str) -> InvestigationView:
        source = parse_source(link)
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(item_id))
            item.add_source(source, at=self._clock.now())
            await uow.investigations.save(item)
            await uow.commit()
        await self._collect(item_id, source.ref)
        return InvestigationView.of(item)

    async def remove_source(self, item_id: str, index: int) -> InvestigationView:
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(item_id))
            item.remove_source(index, at=self._clock.now())
            await uow.investigations.save(item)
            await uow.commit()
        return InvestigationView.of(item)
