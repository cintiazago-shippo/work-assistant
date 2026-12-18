"""Impact's dependency container: wires its adapters to its ports."""

from dependency_injector import containers, providers

from work_assistant.modules.impact.application.importer import (
    ImportConfig,
    ImportGitHubHandler,
    StartImportIfNeverRan,
)
from work_assistant.modules.impact.application.page import CurateHandler, ReportHandler
from work_assistant.modules.impact.application.presenting import (
    DeckHandler,
    ExportDeckHandler,
    GetSettingsHandler,
    GetWhatsNextHandler,
    SetSettingsHandler,
    SetWhatsNextHandler,
)
from work_assistant.modules.impact.application.rating import (
    RateBatchHandler,
    RateHandler,
    RatingConfig,
    RatingRunHandler,
    SetMyLevelHandler,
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
from work_assistant.modules.impact.infrastructure.names import FacadeNameSuggestions
from work_assistant.modules.impact.infrastructure.pptx_writer import PptxDeckWriter
from work_assistant.modules.impact.infrastructure.rater_runs import FacadeRaterRuns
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
    report = providers.Singleton(ReportHandler, **_readers)
    del _readers
    # S3.5.3 — the complexity rating
    rater_runs = providers.Singleton(FacadeRaterRuns, facades=core.facades)
    rating_config = providers.Singleton(
        RatingConfig, daily_cap_usd=core.config.provided["impact_rating_daily_usd"]
    )
    _rating = dict(  # noqa: C408, RUF012
        uow=unit_of_work.provider, clock=core.clock, github=github, jira=jira, runs=rater_runs
    )
    # One batch: it holds the "one at a time" lock and the day the agent budget ran out.
    rate_batch = providers.Singleton(RateBatchHandler, config=rating_config, **_rating)
    rate = providers.Singleton(RateHandler, **_rating)
    del _rating
    rating_run = providers.Singleton(
        RatingRunHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        runs=rater_runs,
        batch=rate_batch,
    )
    set_my_level = providers.Singleton(
        SetMyLevelHandler, uow=unit_of_work.provider, clock=core.clock
    )
    curate = providers.Singleton(CurateHandler, uow=unit_of_work.provider, clock=core.clock)
    # S3.5.5 — present mode
    names = providers.Singleton(FacadeNameSuggestions, facades=core.facades)
    get_settings = providers.Singleton(GetSettingsHandler, uow=unit_of_work.provider, names=names)
    set_settings = providers.Singleton(SetSettingsHandler, uow=unit_of_work.provider, names=names)
    get_whats_next = providers.Singleton(GetWhatsNextHandler, uow=unit_of_work.provider)
    set_whats_next = providers.Singleton(SetWhatsNextHandler, uow=unit_of_work.provider)
    deck = providers.Singleton(
        DeckHandler,
        uow=unit_of_work.provider,
        summary=summary,
        report=report,
        settings=get_settings,
    )
    # S3.5.6 — the export
    export_deck = providers.Singleton(
        ExportDeckHandler, deck=deck, writer=providers.Singleton(PptxDeckWriter)
    )
    status = providers.Singleton(
        ImportStatusHandler, uow=unit_of_work.provider, importer=importer, rater=rate_batch
    )
    refresh = providers.Singleton(RefreshHandler, importer=importer, status=status)
