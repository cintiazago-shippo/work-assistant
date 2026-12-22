"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.signals import Draft, Signal, SignalId
from work_assistant.modules.incidents.domain.sources import SourceRef
from work_assistant.shared_kernel.application.ports import UnitOfWork


class InvestigationRepository(Protocol):
    async def add(self, item: Investigation) -> None: ...

    async def get(self, item_id: InvestigationId) -> Investigation:
        """Raises ``NotFound``."""
        ...

    async def save(self, item: Investigation, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict``."""
        ...

    async def save_source_states(self, item: Investigation) -> None:
        """Only the sources' read states, onto the stored row, without a new version."""
        ...

    async def next_number(self) -> int:
        """1 + the highest number so far."""
        ...

    async def search(
        self, *, kinds: Sequence[str], severities: Sequence[str], statuses: Sequence[str]
    ) -> list[Investigation]:
        """Newest updated first; an empty filter means any."""
        ...


class IncidentsUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def investigations(self) -> InvestigationRepository: ...

    @property
    def signals(self) -> "SignalRepository": ...


class SignalRepository(Protocol):
    async def add(self, signal: Signal) -> None: ...

    async def get(self, signal_id: SignalId) -> Signal:
        """Raises ``NotFound``."""
        ...

    async def save(self, signal: Signal) -> None: ...

    async def remove(self, signal: Signal) -> None: ...

    async def for_investigation(self, investigation_id: str) -> list[Signal]:
        """Newest first (by its own time, else when it was added)."""
        ...

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        """The app-made signals of one source (re-reading replaces them)."""
        ...

    async def count(self, investigation_id: str) -> int: ...


# ----------------------------------------------------------------------------- reading sources


class SourceUnavailable(Exception):
    """The source couldn't be read; ``not_connected`` when its server isn't connected."""

    def __init__(self, reason: str, *, not_connected: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.not_connected = not_connected


@dataclass(frozen=True, slots=True)
class SourceRead:
    signals: list[Draft]
    #: What the source says the investigation is (P5): its title and severity.
    title: str | None = None
    severity: str | None = None


class SourceReader(Protocol):
    """Reads a source with read-only tools only (INC-NFR-02)."""

    async def read(self, source: SourceRef) -> SourceRead:
        """Its signals. Raises ``SourceUnavailable``."""
        ...

    async def preview(self, source: SourceRef) -> SourceRead:
        """Title and severity only (no signals), quickly. Raises ``SourceUnavailable``."""
        ...
