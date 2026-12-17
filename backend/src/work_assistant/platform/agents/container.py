"""Dependency container of the agents platform."""

from pathlib import Path
from typing import ClassVar

from dependency_injector import containers, providers

from work_assistant.platform.agents.application.ports import AgentsConfig
from work_assistant.platform.agents.application.supervisor import RunSupervisor
from work_assistant.platform.agents.application.use_cases import (
    AnswerApprovalHandler,
    CancelRunHandler,
    ClaudeAccess,
    DiscardWorkspaceHandler,
    GetRunHandler,
    ListProfilesHandler,
    ListRunsHandler,
    ResumeRunHandler,
    RunCostsHandler,
    RunLogHandler,
    SendMessageHandler,
    StartRunHandler,
    SummaryHandler,
)
from work_assistant.platform.agents.domain.profile import Runtime
from work_assistant.platform.agents.infrastructure.claude_access import (
    InstalledClaudeCli,
    KeychainClaudeCredentials,
    SdkClaudeProbe,
)
from work_assistant.platform.agents.infrastructure.claude_runtime import ClaudeSdkRunner
from work_assistant.platform.agents.infrastructure.mcp_servers import IntegrationsMcpServers
from work_assistant.platform.agents.infrastructure.profiles import BUILT_IN, YamlProfileCatalog
from work_assistant.platform.agents.infrastructure.repository import SqlAgentsUnitOfWork
from work_assistant.platform.agents.infrastructure.scripted import ScriptedRunner
from work_assistant.platform.agents.infrastructure.workspaces import LocalWorkspaceManager


def _profile_dirs(data_dir: str) -> list[Path]:
    return [BUILT_IN, Path(data_dir) / "agents"]


class AgentsContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    config = providers.Singleton(
        AgentsConfig,
        max_parallel=core.config.provided["agents_max_parallel"],
        daily_budget_usd=core.config.provided["agents_daily_budget_usd"],
    )
    unit_of_work = providers.Factory(
        SqlAgentsUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    profiles = providers.Singleton(
        YamlProfileCatalog,
        directories=providers.Callable(_profile_dirs, core.config.provided["data_dir"]),
        default_run_budget_usd=core.config.provided["agents_run_budget_usd"],
    )
    claude_credentials = providers.Singleton(KeychainClaudeCredentials)
    claude_cli = providers.Singleton(InstalledClaudeCli)
    claude_access = providers.Singleton(
        ClaudeAccess,
        credentials=claude_credentials,
        cli=claude_cli,
        probe=providers.Singleton(SdkClaudeProbe),
    )
    runners = providers.Dict(
        {
            Runtime.SCRIPTED: providers.Singleton(ScriptedRunner),
            Runtime.CLAUDE: providers.Singleton(
                ClaudeSdkRunner, credentials=claude_credentials, cli=claude_cli
            ),
        }
    )
    workspaces = providers.Singleton(
        LocalWorkspaceManager, home=providers.Callable(Path, core.config.provided["data_dir"])
    )
    supervisor = providers.Singleton(
        RunSupervisor,
        uow=unit_of_work.provider,
        clock=core.clock,
        profiles=profiles,
        runners=runners,
        workspaces=workspaces,
        config=config,
        mcp=providers.Singleton(IntegrationsMcpServers, facades=core.facades),
    )

    # Every handler takes the same dependencies.
    _deps: ClassVar[dict[str, object]] = {
        "uow": unit_of_work.provider,
        "clock": core.clock,
        "profiles": profiles,
        "supervisor": supervisor,
        "config": config,
    }
    start_run = providers.Factory(StartRunHandler, workspaces=workspaces, **_deps)
    answer_approval = providers.Factory(AnswerApprovalHandler, **_deps)
    cancel_run = providers.Factory(CancelRunHandler, **_deps)
    resume_run = providers.Factory(ResumeRunHandler, **_deps)
    discard_workspace = providers.Factory(DiscardWorkspaceHandler, workspaces=workspaces, **_deps)
    send_message = providers.Factory(SendMessageHandler, **_deps)
    list_runs = providers.Factory(ListRunsHandler, **_deps)
    run_costs = providers.Factory(RunCostsHandler, **_deps)
    get_run = providers.Factory(GetRunHandler, **_deps)
    run_log = providers.Factory(RunLogHandler, **_deps)
    summary = providers.Factory(SummaryHandler, **_deps)
    list_profiles = providers.Factory(ListProfilesHandler, **_deps)
