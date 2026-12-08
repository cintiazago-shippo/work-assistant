"""This module's dependency container: wires its adapters to its ports."""

from dependency_injector import containers, providers

from work_assistant.modules.{{module}}.application.use_cases import (
    Create{{Entity}}Handler,
    Get{{Entity}}Handler,
    List{{Module}}Handler,
)
from work_assistant.modules.{{module}}.infrastructure.repository import Sql{{Module}}UnitOfWork


class {{Module}}Container(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        Sql{{Module}}UnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )

    create_{{entity}} = providers.Factory(
        Create{{Entity}}Handler, uow=unit_of_work.provider, clock=core.clock
    )
    get_{{entity}} = providers.Factory(Get{{Entity}}Handler, uow=unit_of_work.provider)
    list_{{module}} = providers.Factory(List{{Module}}Handler, uow=unit_of_work.provider)
