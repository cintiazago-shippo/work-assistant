"""Todos module (F7): a fast list of what to do today (specs/features/F7-todos.md)."""

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.modules.todos.api import TODO_COMMANDS, TODOS
from work_assistant.modules.todos.container import TodosContainer
from work_assistant.modules.todos.domain.todo import EVENT_TYPES
from work_assistant.modules.todos.infrastructure.tables import metadata
from work_assistant.modules.todos.interface.mcp import todo_tools
from work_assistant.modules.todos.interface.router import build_router
from work_assistant.shared_kernel.application.facades import FacadeKey
from work_assistant.shared_kernel.application.mcp_tools import McpTool
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import JobDefinition, Module


class TodosModule(Module[TodosContainer]):
    name = "todos"
    schema = "todos"

    def create_container(self, core: CoreContainer) -> TodosContainer:
        return TodosContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: TodosContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                parse=container.parse_quick_add(),
                add=container.add_todo(),
                edit=container.edit_todo(),
                change=container.change_todo(),
                move=container.move_todo(),
                move_overdue=container.move_overdue_to_today(),
                list_todos=container.list_todos(),
                get=container.get_todo(),
                summarize=container.summarize_todos(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return EVENT_TYPES

    def facades(self, container: TodosContainer) -> Mapping[FacadeKey[Any], object]:
        return {TODOS: container.todo_queries(), TODO_COMMANDS: container.todo_commands()}

    def jobs(self, container: TodosContainer) -> Sequence[JobDefinition]:
        # Daily at 03:30 in the user's timezone: todos deleted more than a week ago (M1-D10).
        return [JobDefinition("todos.purge_deleted", container.purge_deleted(), cron="30 3 * * *")]

    def mcp_tools(self, container: TodosContainer) -> Sequence[McpTool]:
        return todo_tools(
            add=container.add_todo(),
            list_todos=container.list_todos(),
            find=container.find_open_todo(),
            change=container.change_todo(),
        )


MODULE = TodosModule()
