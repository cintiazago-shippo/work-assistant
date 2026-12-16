"""Dependency container of the todos module."""

from dependency_injector import containers, providers

from work_assistant.modules.todos.application.use_cases import (
    AddTodoHandler,
    ChangeTodoHandler,
    EditTodoHandler,
    FindOpenTodoHandler,
    GetTodoHandler,
    ListTodosHandler,
    MoveOverdueToTodayHandler,
    MoveTodoHandler,
    ParseQuickAddHandler,
    PurgeDeletedTodos,
    SummarizeTodosHandler,
    TodoCommandsHandler,
    TodoQueriesHandler,
    TodosConfig,
)
from work_assistant.modules.todos.infrastructure.repository import SqlTodosUnitOfWork


class TodosContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    config = providers.Singleton(TodosConfig, jira_base_url=core.config.provided["jira_base_url"])
    unit_of_work = providers.Factory(
        SqlTodosUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )

    # Every handler takes the same three dependencies.
    parse_quick_add = providers.Factory(
        ParseQuickAddHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    add_todo = providers.Factory(
        AddTodoHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    edit_todo = providers.Factory(
        EditTodoHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    change_todo = providers.Factory(
        ChangeTodoHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    move_todo = providers.Factory(
        MoveTodoHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    move_overdue_to_today = providers.Factory(
        MoveOverdueToTodayHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    list_todos = providers.Factory(
        ListTodosHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    find_open_todo = providers.Factory(
        FindOpenTodoHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    get_todo = providers.Factory(
        GetTodoHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    summarize_todos = providers.Factory(
        SummarizeTodosHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    purge_deleted = providers.Factory(
        PurgeDeletedTodos, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    todo_queries = providers.Singleton(
        TodoQueriesHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
    todo_commands = providers.Singleton(
        TodoCommandsHandler, uow=unit_of_work.provider, clock=core.clock, config=config
    )
