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
    ListTicketsHandler,
    RefreshHandler,
    SummaryHandler,
)
from work_assistant.modules.impact.infrastructure.app_reader import FacadeAppReader
from work_assistant.modules.impact.infrastructure.github_reader import FacadeGitHubReader
from work_assistant.modules.impact.infrastructure.jira_reader import FacadeJiraReader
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
    jira = providers.Singleton(FacadeJiraReader, facades=core.facades)
    app = providers.Singleton(FacadeAppReader, facades=core.facades)
    import_config = providers.Singleton(
        ImportConfig, backfill_months=core.config.provided["impact_backfill_months"]
    )
    # One importer: it holds the "one run at a time" lock and the progress the page shows.
    importer = providers.Singleton(
        ImportGitHubHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        github=github,
        jira=jira,
        config=import_config,
    )
    start_if_never_ran = providers.Singleton(
        StartImportIfNeverRan, uow=unit_of_work.provider, importer=importer
    )
    _readers = dict(uow=unit_of_work.provider, clock=core.clock, app=app)  # noqa: C408, RUF012
    deliveries = providers.Singleton(ListDeliveriesHandler, **_readers)
    tickets = providers.Singleton(ListTicketsHandler, **_readers)
    reviews = providers.Singleton(ListReviewsHandler, **_readers)
    summary = providers.Singleton(SummaryHandler, **_readers)
    del _readers
    status = providers.Singleton(ImportStatusHandler, uow=unit_of_work.provider, importer=importer)
    refresh = providers.Singleton(RefreshHandler, importer=importer, status=status)
