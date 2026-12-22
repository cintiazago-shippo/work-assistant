"""This module's dependency container: wires its adapters to its ports."""

from pathlib import Path

from dependency_injector import containers, providers

from work_assistant.modules.incidents.application.analysis import (
    HypothesesHandler,
    InvestigateHandler,
    TimelineHandler,
)
from work_assistant.modules.incidents.application.fix_task import FixTaskHandler
from work_assistant.modules.incidents.application.reproduce import (
    INSTRUCTIONS as REPRO_INSTRUCTIONS,
)
from work_assistant.modules.incidents.application.reproduce import ReproduceHandler
from work_assistant.modules.incidents.application.signals import CollectJob, SignalsHandler
from work_assistant.modules.incidents.application.use_cases import InvestigationsHandler
from work_assistant.modules.incidents.infrastructure.fix_tasks import TasksFixTasks
from work_assistant.modules.incidents.infrastructure.investigator import (
    PlatformInvestigatorAgent,
    TasksLocalRepos,
    WorktreeReproChecker,
)
from work_assistant.modules.incidents.infrastructure.repository import SqlIncidentsUnitOfWork
from work_assistant.modules.incidents.infrastructure.source_reader import FacadeSourceReader


class IncidentsContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlIncidentsUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )

    investigations = providers.Factory(
        InvestigationsHandler, uow=unit_of_work.provider, clock=core.clock, jobs=core.job_queue
    )
    reader = providers.Singleton(
        FacadeSourceReader, facades=core.facades, orgs=core.config.provided["github_orgs"]
    )
    signals = providers.Factory(
        SignalsHandler, uow=unit_of_work.provider, reader=reader, clock=core.clock
    )
    collect_job = providers.Factory(CollectJob, signals=signals)

    hypotheses = providers.Factory(HypothesesHandler, uow=unit_of_work.provider, clock=core.clock)
    timeline = providers.Factory(TimelineHandler, uow=unit_of_work.provider, clock=core.clock)
    agent = providers.Singleton(
        PlatformInvestigatorAgent,
        facades=core.facades,
        data_dir=providers.Callable(Path, core.config.provided["data_dir"]),
    )
    local_repos = providers.Singleton(TasksLocalRepos, facades=core.facades)
    investigate = providers.Factory(
        InvestigateHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        agent=agent,
        repos=local_repos,
    )
    fix_tasks = providers.Singleton(TasksFixTasks, facades=core.facades)
    fix_task = providers.Factory(
        FixTaskHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        tasks=fix_tasks,
        repos=local_repos,
    )
    reproducer_agent = providers.Singleton(
        PlatformInvestigatorAgent,
        facades=core.facades,
        data_dir=providers.Callable(Path, core.config.provided["data_dir"]),
        profile="bug-reproducer",
        instructions=REPRO_INSTRUCTIONS,
        what="the bug reproducer",
    )
    checker = providers.Singleton(WorktreeReproChecker)
    reproduce = providers.Factory(
        ReproduceHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        agent=reproducer_agent,
        repos=local_repos,
        checker=checker,
        tasks=fix_tasks,
    )
