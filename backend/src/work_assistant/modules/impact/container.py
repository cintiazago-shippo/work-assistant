"""Impact's dependency container: wires its adapters to its ports."""

from dependency_injector import containers, providers

from work_assistant.modules.impact.application.importer import (
    ImportConfig,
    ImportGitHubHandler,
    StartImportIfNeverRan,
)
from work_assistant.modules.impact.application.report import (
    ImportStatusHandler,
    ListDeliveriesHandler,
    ListReviewsHandler,
    RefreshHandler,
    SummaryHandler,
)
from work_assistant.modules.impact.infrastructure.github_reader import FacadeGitHubReader
from work_assistant.modules.impact.infrastructure.repository import SqlImpactUnitOfWork


class ImpactContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlImpactUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    github = providers.Singleton(
        FacadeGitHubReader, facades=core.facades, orgs=core.config.provided["github_orgs"]
    )
    import_config = providers.Singleton(
        ImportConfig, backfill_months=core.config.provided["impact_backfill_months"]
    )
    # One importer: it holds the "one run at a time" lock and the progress the page shows.
    importer = providers.Singleton(
        ImportGitHubHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        github=github,
        config=import_config,
    )
    start_if_never_ran = providers.Singleton(
        StartImportIfNeverRan, uow=unit_of_work.provider, importer=importer
    )
    deliveries = providers.Singleton(
        ListDeliveriesHandler, uow=unit_of_work.provider, clock=core.clock
    )
    reviews = providers.Singleton(ListReviewsHandler, uow=unit_of_work.provider, clock=core.clock)
    summary = providers.Singleton(SummaryHandler, uow=unit_of_work.provider, clock=core.clock)
    status = providers.Singleton(ImportStatusHandler, uow=unit_of_work.provider, importer=importer)
    refresh = providers.Singleton(RefreshHandler, importer=importer, status=status)
