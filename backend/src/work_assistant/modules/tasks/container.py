"""This module's dependency container: wires its adapters to its ports."""

from pathlib import Path
from typing import ClassVar

from dependency_injector import containers, providers

from work_assistant.modules.tasks.application.context import (
    AddContextFileHandler,
    AddContextLinkHandler,
    PreviewContextHandler,
    ReadContextAgainHandler,
    RemoveContextHandler,
    RunContextBuilder,
)
from work_assistant.modules.tasks.application.done import TasksDoneHandler
from work_assistant.modules.tasks.application.fix_tasks import FixTasksHandler
from work_assistant.modules.tasks.application.local_repos import LocalReposQuery
from work_assistant.modules.tasks.application.steps import StepsService
from work_assistant.modules.tasks.application.sync import PrSyncService
from work_assistant.modules.tasks.application.use_cases import (
    AddOutcomeHandler,
    ApprovePlanHandler,
    ChangeStatusHandler,
    CreateTaskHandler,
    EditPlanHandler,
    EditTaskHandler,
    GetTaskHandler,
    ListReposHandler,
    ListTasksHandler,
    PlanTaskHandler,
    RemoveOutcomeHandler,
    RunFinishedHandler,
    SetTaskReposHandler,
)
from work_assistant.modules.tasks.infrastructure.agent_runs import PlatformAgentRuns
from work_assistant.modules.tasks.infrastructure.context_store import FileContextStore
from work_assistant.modules.tasks.infrastructure.jira import IntegrationsJiraTickets
from work_assistant.modules.tasks.infrastructure.link_reader import IntegrationsLinkReader
from work_assistant.modules.tasks.infrastructure.pr_status import GitHubPullRequestStatus
from work_assistant.modules.tasks.infrastructure.pull_requests import GitPullRequests
from work_assistant.modules.tasks.infrastructure.repo_scanner import GitRepoScanner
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
    scanner = providers.Singleton(
        GitRepoScanner, root=core.config.provided["repos_root"], clock=core.clock
    )
    local_repos = providers.Singleton(LocalReposQuery, scanner=scanner)
    fix_tasks = providers.Factory(FixTasksHandler, uow=unit_of_work.provider, clock=core.clock)
    list_repos = providers.Factory(
        ListReposHandler, uow=unit_of_work.provider, clock=core.clock, scanner=scanner
    )
    set_repos = providers.Factory(
        SetTaskReposHandler, uow=unit_of_work.provider, clock=core.clock, scanner=scanner
    )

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

    agent_runs = providers.Singleton(PlatformAgentRuns, facades=core.facades)
    link_reader = providers.Singleton(IntegrationsLinkReader, facades=core.facades)
    context_store = providers.Singleton(
        FileContextStore, data_dir=providers.Callable(Path, core.config.provided["data_dir"])
    )
    _context_deps: ClassVar[dict[str, object]] = {
        "uow": unit_of_work.provider,
        "clock": core.clock,
        "reader": link_reader,
        "store": context_store,
    }
    run_context = providers.Factory(RunContextBuilder, **_context_deps)
    add_context_link = providers.Factory(AddContextLinkHandler, **_context_deps)
    add_context_file = providers.Factory(AddContextFileHandler, **_context_deps)
    remove_context = providers.Factory(RemoveContextHandler, **_context_deps)
    read_context_again = providers.Factory(ReadContextAgainHandler, **_context_deps)
    preview_context = providers.Factory(PreviewContextHandler, **_context_deps)
    plan_task = providers.Factory(
        PlanTaskHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        runs=agent_runs,
        context=run_context,
    )
    run_finished = providers.Factory(
        RunFinishedHandler, uow=unit_of_work.provider, clock=core.clock, runs=agent_runs
    )
    pull_requests = providers.Singleton(GitPullRequests)
    pr_status = providers.Singleton(GitHubPullRequestStatus, facades=core.facades)
    steps = providers.Factory(
        StepsService,
        uow=unit_of_work.provider,
        clock=core.clock,
        runs=agent_runs,
        context=run_context,
        prs=pull_requests,
    )
    pr_sync = providers.Factory(
        PrSyncService,
        uow=unit_of_work.provider,
        clock=core.clock,
        status=pr_status,
        prs=pull_requests,
        runs=agent_runs,
        steps=steps,
    )
    edit_plan = providers.Factory(EditPlanHandler, uow=unit_of_work.provider, clock=core.clock)
    approve_plan = providers.Factory(
        ApprovePlanHandler, uow=unit_of_work.provider, clock=core.clock
    )
    # Impact reads tasks done in a period (S3.5.2).
    tasks_done = providers.Singleton(TasksDoneHandler, uow=unit_of_work.provider)
