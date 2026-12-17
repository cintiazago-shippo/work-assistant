"""Agents platform (specs/04): runs of agent profiles with a live log, approvals and
budgets. Runtimes: scripted (demo, tests); Claude Agent SDK arrives in S2.2."""

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.platform.agents.api import (
    AGENT_CANCEL,
    AGENT_DISCARD,
    AGENT_MESSAGE,
    AGENT_RUN,
    AGENT_RUN_COSTS,
    AGENT_RUNS,
)
from work_assistant.platform.agents.container import AgentsContainer
from work_assistant.platform.agents.domain.events import RunLogged
from work_assistant.platform.agents.domain.run import EVENT_TYPES
from work_assistant.platform.agents.infrastructure.tables import metadata
from work_assistant.platform.agents.interface.router import build_router
from work_assistant.shared_kernel.application.facades import FacadeKey
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import Module


class AgentsModule(Module[AgentsContainer]):
    name = "agents"
    schema = "agents"

    def create_container(self, core: CoreContainer) -> AgentsContainer:
        return AgentsContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: AgentsContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                start=container.start_run(),
                answer=container.answer_approval(),
                cancel=container.cancel_run(),
                resume=container.resume_run(),
                discard=container.discard_workspace(),
                message=container.send_message(),
                list_runs=container.list_runs(),
                get_run=container.get_run(),
                run_log=container.run_log(),
                summary=container.summary(),
                profiles=container.list_profiles(),
                claude=container.claude_access(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return (*EVENT_TYPES, RunLogged)

    def facades(self, container: AgentsContainer) -> Mapping[FacadeKey[Any], object]:
        return {
            AGENT_RUNS: container.start_run(),
            AGENT_RUN: container.get_run(),
            AGENT_MESSAGE: container.send_message(),
            AGENT_CANCEL: container.cancel_run(),
            AGENT_DISCARD: container.discard_workspace(),
            AGENT_RUN_COSTS: container.run_costs(),
        }

    async def on_startup(self, container: AgentsContainer) -> None:
        await container.supervisor().start()

    async def on_shutdown(self, container: AgentsContainer) -> None:
        await container.supervisor().stop()


MODULE = AgentsModule()
