"""{{label}} module: everything it plugs into the app (specs/01-architecture.md §4)."""

from collections.abc import Sequence

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.{{module}}.container import {{Module}}Container
from work_assistant.modules.{{module}}.domain.{{entity}} import {{Entity}}Created
from work_assistant.modules.{{module}}.infrastructure.tables import metadata
from work_assistant.modules.{{module}}.interface.router import build_router
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import Module


class {{Module}}Module(Module[{{Module}}Container]):
    name = "{{module}}"
    schema = "{{module}}"

    def create_container(self, core: CoreContainer) -> {{Module}}Container:
        return {{Module}}Container(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: {{Module}}Container) -> Sequence[APIRouter]:
        return [
            build_router(
                create=container.create_{{entity}}(),
                get=container.get_{{entity}}(),
                list_all=container.list_{{module}}(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [{{Entity}}Created]


MODULE = {{Module}}Module()
