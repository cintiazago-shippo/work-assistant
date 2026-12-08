"""Use cases (commands and queries). Depend only on ports and the domain."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.{{module}}.application.ports import {{Module}}UnitOfWork
from work_assistant.modules.{{module}}.domain.{{entity}} import {{Entity}}, {{Entity}}Id
from work_assistant.shared_kernel.application.ports import Clock

type UowFactory = Callable[[], {{Module}}UnitOfWork]


@dataclass(frozen=True)
class {{Entity}}View:
    """Read DTO returned to the interface layer."""

    id: str
    title: str
    created_at: datetime
    version: int

    @staticmethod
    def of(item: {{Entity}}) -> "{{Entity}}View":
        return {{Entity}}View(
            id=str(item.id), title=item.title, created_at=item.created_at, version=item.version
        )


@dataclass(frozen=True)
class Create{{Entity}}:
    title: str


class Create{{Entity}}Handler:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, cmd: Create{{Entity}}) -> {{Entity}}View:
        item = {{Entity}}.create(title=cmd.title, at=self._clock.now())
        async with self._uow() as uow:
            await uow.{{module}}.add(item)
            await uow.commit()
        return {{Entity}}View.of(item)


class Get{{Entity}}Handler:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def __call__(self, item_id: str) -> {{Entity}}View:
        async with self._uow() as uow:
            return {{Entity}}View.of(await uow.{{module}}.get({{Entity}}Id.parse(item_id)))


class List{{Module}}Handler:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def __call__(self, limit: int = 100) -> list[{{Entity}}View]:
        async with self._uow() as uow:
            return [{{Entity}}View.of(item) for item in await uow.{{module}}.latest(limit)]
