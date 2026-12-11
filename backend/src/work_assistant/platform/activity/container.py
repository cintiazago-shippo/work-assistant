"""Dependency container of the activity log."""

from dependency_injector import containers, providers

from work_assistant.platform.activity.application.use_cases import (
    ActivityQueriesService,
    ListActivityHandler,
    LogActivityHandler,
    RecordActivity,
)
from work_assistant.platform.activity.infrastructure.repository import SqlActivityUnitOfWork


class ActivityContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlActivityUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )

    record_activity = providers.Factory(RecordActivity, uow=unit_of_work.provider, clock=core.clock)
    log_activity = providers.Factory(
        LogActivityHandler, uow=unit_of_work.provider, clock=core.clock
    )
    list_activity = providers.Factory(ListActivityHandler, uow=unit_of_work.provider)
    queries = providers.Singleton(ActivityQueriesService, uow=unit_of_work.provider)
