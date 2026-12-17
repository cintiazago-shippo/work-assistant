"""Dependency container of the performance module."""

from dependency_injector import containers, providers

from work_assistant.modules.performance.application.coach import (
    AcceptSuggestionHandler,
    CoachRunFinishedHandler,
    DismissSuggestionHandler,
    RunCoachHandler,
)
from work_assistant.modules.performance.application.day_review import (
    ChooseTodoHandler,
    CloseDayHandler,
    EditDayHandler,
    GetDayHandler,
    ListDaysHandler,
    ReopenDayHandler,
)
from work_assistant.modules.performance.application.days import DayConfig, OpenDayHandler
from work_assistant.modules.performance.application.reminder import (
    GetReminderHandler,
    ReminderShownHandler,
    SetReminderHandler,
)
from work_assistant.modules.performance.application.start import (
    GetStartHandler,
    SkipDayHandler,
    SkipStartHandler,
    StartDayHandler,
)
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
from work_assistant.modules.performance.domain.day import parse_day_start
from work_assistant.modules.performance.infrastructure.day_sources import (
    FacadeCoachRuns,
    FacadeDayActivity,
    FacadeRunReasons,
    FacadeTodoLists,
    GitHubDayReader,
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

    # The day (S4.1).
    day_config = providers.Singleton(
        DayConfig,
        starts_at=providers.Callable(parse_day_start, core.config.provided["day_starts_at"]),
    )
    todo_lists = providers.Singleton(FacadeTodoLists, facades=core.facades)
    day_activity = providers.Singleton(FacadeDayActivity, facades=core.facades)
    run_reasons = providers.Singleton(FacadeRunReasons, facades=core.facades)
    coach_runs = providers.Singleton(FacadeCoachRuns, facades=core.facades)
    github_day = providers.Singleton(
        GitHubDayReader, facades=core.facades, orgs=core.config.provided["github_orgs"]
    )
    open_day = providers.Factory(
        OpenDayHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        config=day_config,
        todos=todo_lists,
    )
    _sources = dict(  # noqa: C408, RUF012 - keyword arguments for the handlers below
        uow=unit_of_work.provider,
        clock=core.clock,
        config=day_config,
        todos=todo_lists,
        activity=day_activity,
        github=github_day,
        runs=run_reasons,
        coach=coach_runs,
    )
    get_day = providers.Singleton(GetDayHandler, **_sources)
    edit_day = providers.Singleton(EditDayHandler, **_sources)
    choose_todo = providers.Singleton(ChooseTodoHandler, **_sources)
    close_day = providers.Singleton(CloseDayHandler, **_sources)
    reopen_day = providers.Singleton(ReopenDayHandler, **_sources)
    list_days = providers.Singleton(ListDaysHandler, **_sources)
    run_coach = providers.Singleton(RunCoachHandler, **_sources)
    coach_finished = providers.Singleton(CoachRunFinishedHandler, **_sources)
    accept_suggestion = providers.Singleton(AcceptSuggestionHandler, **_sources)
    dismiss_suggestion = providers.Singleton(DismissSuggestionHandler, **_sources)
    get_start = providers.Singleton(GetStartHandler, **_sources)
    start_day = providers.Singleton(StartDayHandler, **_sources)
    skip_start = providers.Singleton(SkipStartHandler, **_sources)
    skip_day = providers.Singleton(SkipDayHandler, **_sources)
    get_reminder = providers.Singleton(GetReminderHandler, **_sources)
    set_reminder = providers.Singleton(SetReminderHandler, **_sources)
    reminder_shown = providers.Singleton(ReminderShownHandler, **_sources)
    del _sources
