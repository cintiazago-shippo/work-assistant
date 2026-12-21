"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from collections.abc import Sequence
from typing import Protocol

from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.shared_kernel.application.ports import UnitOfWork


class InvestigationRepository(Protocol):
    async def add(self, item: Investigation) -> None: ...

    async def get(self, item_id: InvestigationId) -> Investigation:
        """Raises ``NotFound``."""
        ...

    async def save(self, item: Investigation, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict``."""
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
