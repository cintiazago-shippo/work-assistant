"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from typing import Protocol

from work_assistant.modules.{{module}}.domain.{{entity}} import {{Entity}}, {{Entity}}Id
from work_assistant.shared_kernel.application.ports import UnitOfWork


class {{Entity}}Repository(Protocol):
    async def add(self, item: {{Entity}}) -> None: ...

    async def get(self, item_id: {{Entity}}Id) -> {{Entity}}:
        """Raises ``NotFound``."""
        ...

    async def latest(self, limit: int) -> list[{{Entity}}]: ...


class {{Module}}UnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def {{module}}(self) -> {{Entity}}Repository: ...
