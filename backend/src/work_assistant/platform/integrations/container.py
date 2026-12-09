"""Dependency container of the integrations platform."""

from typing import ClassVar

from dependency_injector import containers, providers

from work_assistant.platform.integrations.application.use_cases import (
    AddServerHandler,
    CheckAllOnStartup,
    CheckJob,
    CheckServerHandler,
    ImportServersHandler,
    ListServersHandler,
    McpServersService,
    PreviewImportHandler,
    RemoveServerHandler,
    UpdateServerHandler,
)
from work_assistant.platform.integrations.infrastructure.checks import JobCheckQueue
from work_assistant.platform.integrations.infrastructure.claude_code_files import ClaudeCodeFiles
from work_assistant.platform.integrations.infrastructure.probe import SdkMcpProbe
from work_assistant.platform.integrations.infrastructure.repository import (
    SqlIntegrationsUnitOfWork,
)
from work_assistant.platform.integrations.infrastructure.secrets import KeychainSecretStore


class IntegrationsContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlIntegrationsUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    secrets = providers.Singleton(KeychainSecretStore)
    probe = providers.Singleton(SdkMcpProbe)
    checks = providers.Singleton(JobCheckQueue, jobs=core.job_queue)
    claude_code = providers.Singleton(ClaudeCodeFiles)

    # Every handler takes the same dependencies.
    _deps: ClassVar[dict[str, object]] = {
        "uow": unit_of_work.provider,
        "clock": core.clock,
        "secrets": secrets,
        "probe": probe,
        "checks": checks,
        "claude_code": claude_code,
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
    mcp_servers = providers.Singleton(McpServersService, **_deps)
