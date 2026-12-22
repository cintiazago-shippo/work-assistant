"""Dependency container of the integrations platform."""

from typing import ClassVar

from dependency_injector import containers, providers

from work_assistant.platform.integrations.application.atlassian import (
    AtlassianConfig,
    AtlassianStatusHandler,
    ConnectAtlassianHandler,
    JiraService,
)
from work_assistant.platform.integrations.application.github import (
    ConnectGitHubHandler,
    GitHubConfig,
    GitHubStatusHandler,
)
from work_assistant.platform.integrations.application.incident_sources import (
    IncidentSourcesHandler,
    McpReaderService,
)
from work_assistant.platform.integrations.application.use_cases import (
    AddServerHandler,
    CancelSignInHandler,
    CheckAllOnStartup,
    CheckJob,
    CheckServerHandler,
    ImportServersHandler,
    ListServersHandler,
    McpServersService,
    PreviewImportHandler,
    RemoveServerHandler,
    SignInHandler,
    SignOutHandler,
    UpdateServerHandler,
)
from work_assistant.platform.integrations.infrastructure.checks import JobCheckQueue
from work_assistant.platform.integrations.infrastructure.claude_code_files import ClaudeCodeFiles
from work_assistant.platform.integrations.infrastructure.github_cli import InstalledGhCli
from work_assistant.platform.integrations.infrastructure.github_gateway import (
    RestGitHubGateway,
    RestGitHubReviewWriter,
)
from work_assistant.platform.integrations.infrastructure.oauth import (
    KeychainOAuthTokens,
    SdkOAuthSignIn,
)
from work_assistant.platform.integrations.infrastructure.probe import SdkMcpProbe
from work_assistant.platform.integrations.infrastructure.proxy import PROXY_PATH, ProxyGrants
from work_assistant.platform.integrations.infrastructure.repository import (
    SqlIntegrationsUnitOfWork,
)
from work_assistant.platform.integrations.infrastructure.secrets import KeychainSecretStore
from work_assistant.platform.integrations.infrastructure.tool_caller import OAuthMcpToolCaller
from work_assistant.platform.integrations.infrastructure.web_pages import HttpWebPages


class IntegrationsContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlIntegrationsUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    secrets = providers.Singleton(KeychainSecretStore)
    gh = providers.Singleton(InstalledGhCli)
    probe = providers.Singleton(SdkMcpProbe, gh=gh)
    checks = providers.Singleton(JobCheckQueue, jobs=core.job_queue)
    claude_code = providers.Singleton(ClaudeCodeFiles)
    sign_in = providers.Singleton(SdkOAuthSignIn)
    github = providers.Singleton(
        RestGitHubGateway, gh=gh, api_url=core.config.provided["github_api_url"]
    )
    github_review_writer = providers.Singleton(RestGitHubReviewWriter, gateway=github)
    github_config = providers.Singleton(
        GitHubConfig, mcp_url=core.config.provided["github_mcp_url"]
    )
    tokens = providers.Singleton(KeychainOAuthTokens)
    proxy = providers.Singleton(
        ProxyGrants,
        gh=gh,
        base_url=providers.Callable(
            lambda port: f"http://127.0.0.1:{port}/api/v1/integrations{PROXY_PATH}",
            core.config.provided["port"],
        ),
    )

    # Every handler takes the same dependencies.
    _deps: ClassVar[dict[str, object]] = {
        "uow": unit_of_work.provider,
        "clock": core.clock,
        "secrets": secrets,
        "probe": probe,
        "checks": checks,
        "claude_code": claude_code,
        "sign_in": sign_in,
        "tokens": tokens,
        "proxy": proxy,
    }
    list_servers = providers.Factory(ListServersHandler, **_deps)
    add_server = providers.Factory(AddServerHandler, **_deps)
    update_server = providers.Factory(UpdateServerHandler, **_deps)
    remove_server = providers.Factory(RemoveServerHandler, **_deps)
    check_server = providers.Factory(CheckServerHandler, **_deps)
    check_job = providers.Factory(CheckJob, check=check_server)
    check_all = providers.Factory(CheckAllOnStartup, **_deps)
    preview_import = providers.Factory(PreviewImportHandler, **_deps)
    import_servers = providers.Factory(ImportServersHandler, **_deps)
    start_sign_in = providers.Factory(SignInHandler, **_deps)
    cancel_sign_in = providers.Factory(CancelSignInHandler, **_deps)
    sign_out = providers.Factory(SignOutHandler, **_deps)
    mcp_servers = providers.Singleton(McpServersService, **_deps)
    _github_deps: ClassVar[dict[str, object]] = {
        "uow": unit_of_work.provider,
        "clock": core.clock,
        "checks": checks,
        "gh": gh,
        "gateway": github,
        "config": github_config,
    }
    atlassian_config = providers.Singleton(
        AtlassianConfig,
        mcp_url=core.config.provided["atlassian_mcp_url"],
        site_url=core.config.provided["jira_base_url"],
    )
    _atlassian_deps: ClassVar[dict[str, object]] = {
        "uow": unit_of_work.provider,
        "clock": core.clock,
        "checks": checks,
        "config": atlassian_config,
    }
    atlassian_status = providers.Factory(AtlassianStatusHandler, **_atlassian_deps)
    connect_atlassian = providers.Factory(ConnectAtlassianHandler, **_atlassian_deps)
    web_pages = providers.Singleton(HttpWebPages)
    tool_caller = providers.Singleton(OAuthMcpToolCaller)
    jira = providers.Singleton(
        JiraService,
        uow=unit_of_work.provider,
        caller=tool_caller,
        config=atlassian_config,
    )
    incident_source_urls = providers.Dict(
        newrelic=core.config.provided["newrelic_mcp_url"],
        incidentio=core.config.provided["incidentio_mcp_url"],
        slack=core.config.provided["slack_mcp_url"],
    )
    incident_sources = providers.Factory(
        IncidentSourcesHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        checks=checks,
        tokens=tokens,
        secrets=secrets,
        urls=incident_source_urls,
    )
    mcp_reader = providers.Singleton(
        McpReaderService,
        uow=unit_of_work.provider,
        caller=tool_caller,
        secrets=secrets,
        urls=incident_source_urls,
    )
    github_status = providers.Factory(GitHubStatusHandler, **_github_deps)
    connect_github = providers.Factory(ConnectGitHubHandler, **_github_deps)
