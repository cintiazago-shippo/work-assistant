"""Signals (S6.2, INC-FR-02, 11): reading the sources in the background, my own signals,
and the preview a pasted link gets."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from structlog import get_logger

from work_assistant.modules.incidents.application.ports import (
    IncidentsUnitOfWork,
    SourceRead,
    SourceReader,
    SourceUnavailable,
)
from work_assistant.modules.incidents.application.use_cases import SourceView, parse
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.signals import MAX_SIGNALS, Signal, SignalId
from work_assistant.modules.incidents.domain.sources import SourceRef, parse_source
from work_assistant.modules.incidents.domain.timeline import MAX_ENTRIES, TimelineEntry
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

log = get_logger(__name__)

#: The dialog waits at most this for a source's title (P5).
PREVIEW_S = 5.0
#: A source read gives up after this.
READ_S = 25.0


@dataclass(frozen=True, slots=True)
class SignalView:
    id: str
    source: str | None
    kind: str
    title: str
    body_md: str
    data: dict[str, Any]
    url: str | None
    at: datetime | None
    added_by: str
    created_at: datetime

    @staticmethod
    def of(s: Signal) -> "SignalView":
        return SignalView(
            str(s.id), s.source, s.kind, s.title, s.body_md, s.data, s.url, s.at, s.added_by,
            s.created_at,
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class SignalsView:
    items: tuple[SignalView, ...]
    sources: tuple[SourceView, ...]


@dataclass(frozen=True, slots=True)
class PreviewView:
    source: SourceView
    kind: str
    title: str | None
    severity: str | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class NewSignal:
    investigation_id: str
    kind: str
    title: str
    body_md: str = ""
    url: str | None = None


def _states(item: Investigation) -> tuple[SourceView, ...]:
    return tuple(SourceView.of(s) for s in item.sources)


class SignalsHandler:
    def __init__(
        self, uow: Callable[[], IncidentsUnitOfWork], reader: SourceReader, clock: Clock
    ) -> None:
        self._uow = uow
        self._reader = reader
        self._clock = clock

    # --- reading the sources ------------------------------------------------------------

    async def preview(self, link: str) -> PreviewView:
        """What a pasted link is, and its title and severity when the source answers in
        time (P5)."""
        parsed = parse(link)
        source = parse_source(link)
        try:
            async with asyncio.timeout(PREVIEW_S):
                read = await self._reader.preview(source)
        except SourceUnavailable as error:
            return PreviewView(parsed.source, parsed.kind, None, None, error.reason)
        except TimeoutError:
            return PreviewView(
                parsed.source, parsed.kind, None, None, f"no answer within {PREVIEW_S:.0f} s"
            )
        return PreviewView(parsed.source, parsed.kind, read.title, read.severity, None)

    async def collect(self, investigation_id: str, ref: str | None = None) -> None:
        """Job ``incidents.collect``: read every source (or one), replacing the app's signals
        of each; mine stay. A removed investigation or source is skipped."""
        try:
            async with self._uow() as uow:
                item = await uow.investigations.get(InvestigationId.parse(investigation_id))
                refs = [s.ref for s in item.sources if ref is None or s.ref == ref]
                now = self._clock.now()
                for r in refs:
                    item.source_state(r, "collecting", at=now)
                await uow.investigations.save_source_states(item)
                await uow.commit()
        except NotFound:
            return
        sources = [s for s in item.sources if s.ref in refs]
        reads = await asyncio.gather(*(self._read(s) for s in sources))
        for source, (read, state, reason, took) in zip(sources, reads, strict=True):
            await self._store(
                investigation_id, source=source, read=read, state=state, reason=reason, took=took
            )

    async def _read(self, source: SourceRef) -> tuple[SourceRead | None, str, str | None, int]:
        started = time.monotonic()
        read: SourceRead | None = None
        state, reason = "collected", None
        try:
            async with asyncio.timeout(READ_S):
                read = await self._reader.read(source)
        except SourceUnavailable as error:
            state = "not_connected" if error.not_connected else "failed"
            reason = error.reason
        except TimeoutError:
            state, reason = "failed", f"no answer within {READ_S:.0f} s"
        except Exception as error:  # a reader bug must not leave the source "collecting"
            log.exception("incidents.collect_failed", source=source.ref)
            state, reason = "failed", f"couldn't read it ({type(error).__name__})"
        return read, state, reason, int((time.monotonic() - started) * 1000)

    async def _store(
        self,
        investigation_id: str,
        *,
        source: SourceRef,
        read: SourceRead | None,
        state: str,
        reason: str | None,
        took: int,
    ) -> None:
        now = self._clock.now()
        try:
            async with self._uow() as uow:
                item = await uow.investigations.get(InvestigationId.parse(investigation_id))
                if source.ref not in {s.ref for s in item.sources}:
                    return
                if read is not None:
                    await uow.signals.remove_from_source(investigation_id, source.ref)
                    room = MAX_SIGNALS - await uow.signals.count(investigation_id)
                    for draft in read.signals[: max(room, 0)]:
                        await uow.signals.add(
                            Signal.from_source(
                                investigation_id=investigation_id, source=source.ref,
                                draft=draft, created=now,
                            )
                        )  # fmt: skip
                    await uow.timeline.remove_from_source(investigation_id, source.ref)
                    room = MAX_ENTRIES - await uow.timeline.count(investigation_id)
                    for entry in read.timeline[: max(room, 0)]:
                        await uow.timeline.add(
                            TimelineEntry.new(
                                investigation_id=investigation_id, kind="source", draft=entry,
                                created=now, source=source.ref,
                            )
                        )  # fmt: skip
                titled = bool(read and read.title and item.title == source.label)
                if read and read.title and titled:
                    item.edit(at=now, title=read.title)  # opened without a title
                item.source_state(source.ref, state, at=now, reason=reason, took_ms=took)
                if titled:
                    await uow.investigations.save(item)  # a real edit: a new version
                else:
                    await uow.investigations.save_source_states(item)
                await uow.commit()
        except NotFound:
            return

    # --- the tab --------------------------------------------------------------------

    async def list(self, investigation_id: str) -> SignalsView:
        async with self._uow() as uow:
            item = await uow.investigations.get(InvestigationId.parse(investigation_id))
            found = await uow.signals.for_investigation(investigation_id)
        return SignalsView(tuple(SignalView.of(s) for s in found), _states(item))

    async def add(self, cmd: NewSignal) -> SignalView:
        now = self._clock.now()
        async with self._uow() as uow:
            await uow.investigations.get(InvestigationId.parse(cmd.investigation_id))
            if await uow.signals.count(cmd.investigation_id) >= MAX_SIGNALS:
                raise InvariantViolation(f"an investigation has at most {MAX_SIGNALS} signals")
            signal = Signal.mine(
                investigation_id=cmd.investigation_id, kind=cmd.kind, title=cmd.title,
                body_md=cmd.body_md, url=cmd.url, at=now,
            )  # fmt: skip
            await uow.signals.add(signal)
            await uow.commit()
        return SignalView.of(signal)

    async def edit(
        self,
        investigation_id: str,
        signal_id: str,
        *,
        title: str | None,
        body_md: str | None,
        url: str | None,
    ) -> SignalView:
        async with self._uow() as uow:
            signal = await self._mine(uow, investigation_id, signal_id)
            signal.edit(at=self._clock.now(), title=title, body_md=body_md, url=url)
            await uow.signals.save(signal)
            await uow.commit()
        return SignalView.of(signal)

    async def remove(self, investigation_id: str, signal_id: str) -> None:
        async with self._uow() as uow:
            signal = await self._mine(uow, investigation_id, signal_id)
            if signal.added_by != "me":
                raise InvariantViolation("signals the app read can't be removed; collect again")
            await uow.signals.remove(signal)
            await uow.commit()

    @staticmethod
    async def _mine(uow: IncidentsUnitOfWork, investigation_id: str, signal_id: str) -> Signal:
        signal = await uow.signals.get(SignalId.parse(signal_id))
        if signal.investigation_id != investigation_id:
            raise NotFound(f"signal {signal_id} not found")
        return signal


class CollectJob:
    """The ``incidents.collect`` job's entry point."""

    def __init__(self, signals: SignalsHandler) -> None:
        self._signals = signals

    async def __call__(self, investigation_id: str, ref: str | None = None) -> None:
        await self._signals.collect(investigation_id, ref)
