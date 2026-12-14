"""Dependency container of the performance module."""

from dependency_injector import containers, providers

from work_assistant.modules.performance.application.use_cases import (
    ArchiveGoalHandler,
    CountTodosForGoals,
    CreateGoalHandler,
    EditGoalHandler,
    GetGoalHandler,
    ListGoalsHandler,
    RestoreGoalHandler,
    UpdateProgressHandler,
)
from work_assistant.modules.performance.infrastructure.repository import (
    ActivityTodoCompletions,
    SqlPerformanceUnitOfWork,
)


class PerformanceContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlPerformanceUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    completions = providers.Singleton(ActivityTodoCompletions, facades=core.facades)

    # Every handler takes the same three dependencies.
    create_goal = providers.Factory(
        CreateGoalHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    edit_goal = providers.Factory(
        EditGoalHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    update_progress = providers.Factory(
        UpdateProgressHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    archive_goal = providers.Factory(
        ArchiveGoalHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    restore_goal = providers.Factory(
        RestoreGoalHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    list_goals = providers.Factory(
        ListGoalsHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    get_goal = providers.Factory(
        GetGoalHandler, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
    count_todos = providers.Factory(
        CountTodosForGoals, uow=unit_of_work.provider, clock=core.clock, completions=completions
    )
