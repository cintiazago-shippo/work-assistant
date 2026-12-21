"""This module's dependency container: wires its adapters to its ports."""

from dependency_injector import containers, providers

from work_assistant.modules.incidents.application.use_cases import InvestigationsHandler
from work_assistant.modules.incidents.infrastructure.repository import SqlIncidentsUnitOfWork


class IncidentsContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlIncidentsUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )

    investigations = providers.Factory(
        InvestigationsHandler, uow=unit_of_work.provider, clock=core.clock
    )
