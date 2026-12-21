"""Integrations platform (specs/04 §6): the MCP servers the app and its agents use —
connections, secrets in the Keychain, health checks, import from Claude Code. Gateways
(GitHub, Jira…) arrive in later slices."""

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.platform.integrations.api import (
    CONFLUENCE,
    GITHUB,
    GITHUB_REVIEW_WRITER,
    JIRA,
    MCP_READER,
    MCP_SERVERS,
    WEB,
)
from work_assistant.platform.integrations.container import IntegrationsContainer
from work_assistant.platform.integrations.domain.connection import EVENT_TYPES
from work_assistant.platform.integrations.infrastructure.checks import CHECK_JOB
from work_assistant.platform.integrations.infrastructure.proxy import (
    PROXY_PATH,
    build_proxy_router,
)
from work_assistant.platform.integrations.infrastructure.tables import metadata
from work_assistant.platform.integrations.interface.router import build_router
from work_assistant.shared_kernel.application.facades import FacadeKey
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import JobDefinition, Module


class IntegrationsModule(Module[IntegrationsContainer]):
    name = "integrations"
    schema = "integrations"
    self_authenticated_paths = (f"{PROXY_PATH}/",)  # per-run keys (M2-D15)

    def create_container(self, core: CoreContainer) -> IntegrationsContainer:
        return IntegrationsContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: IntegrationsContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                list_servers=container.list_servers(),
                add=container.add_server(),
                update=container.update_server(),
                remove=container.remove_server(),
                check=container.check_server(),
                preview=container.preview_import(),
                import_servers=container.import_servers(),
                sign_in=container.start_sign_in(),
                cancel_sign_in=container.cancel_sign_in(),
                sign_out=container.sign_out(),
                github_status=container.github_status(),
                connect_github=container.connect_github(),
                atlassian_status=container.atlassian_status(),
                connect_atlassian=container.connect_atlassian(),
                incident_sources=container.incident_sources(),
            ),
            build_proxy_router(container.proxy()),
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return EVENT_TYPES

    def jobs(self, container: IntegrationsContainer) -> Sequence[JobDefinition]:
        # A check that fails is recorded, not retried; a crash mid-check is retried once.
        return [JobDefinition(CHECK_JOB, container.check_job(), retries=1)]

    def facades(self, container: IntegrationsContainer) -> Mapping[FacadeKey[Any], object]:
        return {
            MCP_SERVERS: container.mcp_servers(),
            GITHUB: container.github(),
            GITHUB_REVIEW_WRITER: container.github_review_writer(),
            JIRA: container.jira(),
            MCP_READER: container.mcp_reader(),
            CONFLUENCE: container.jira(),  # the same Atlassian service reads pages
            WEB: container.web_pages(),
        }

    async def on_startup(self, container: IntegrationsContainer) -> None:
        await container.check_all()()

    async def on_shutdown(self, container: IntegrationsContainer) -> None:
        await container.proxy().aclose()


MODULE = IntegrationsModule()
