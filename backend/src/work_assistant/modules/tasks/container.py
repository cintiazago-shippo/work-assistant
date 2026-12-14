"""This module's dependency container: wires its adapters to its ports."""

from dependency_injector import containers, providers

from work_assistant.modules.tasks.application.use_cases import (
    AddOutcomeHandler,
    ChangeStatusHandler,
    CreateTaskHandler,
    EditTaskHandler,
    GetTaskHandler,
    ListTasksHandler,
    RemoveOutcomeHandler,
)
from work_assistant.modules.tasks.infrastructure.jira import IntegrationsJiraTickets
from work_assistant.modules.tasks.infrastructure.repository import SqlTasksUnitOfWork


class TasksContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlTasksUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    jira = providers.Singleton(IntegrationsJiraTickets, facades=core.facades)

    create_task = providers.Factory(
        CreateTaskHandler, uow=unit_of_work.provider, clock=core.clock, jira=jira
    )
    get_task = providers.Factory(GetTaskHandler, uow=unit_of_work.provider, clock=core.clock)
    list_tasks = providers.Factory(ListTasksHandler, uow=unit_of_work.provider, clock=core.clock)
    edit_task = providers.Factory(EditTaskHandler, uow=unit_of_work.provider, clock=core.clock)
    change_status = providers.Factory(
        ChangeStatusHandler, uow=unit_of_work.provider, clock=core.clock
    )
    add_outcome = providers.Factory(AddOutcomeHandler, uow=unit_of_work.provider, clock=core.clock)
    remove_outcome = providers.Factory(
        RemoveOutcomeHandler, uow=unit_of_work.provider, clock=core.clock
    )
