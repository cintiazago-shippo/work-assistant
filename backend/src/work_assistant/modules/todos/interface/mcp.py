"""Todos over the app's MCP server (TOD-FR-09, M2-D18): ``todos_add``, ``todos_list``,
``todos_complete``. Everything added here is tagged ``source = mcp``."""

from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel, Field

from work_assistant.modules.todos.application.use_cases import (
    AddTodoHandler,
    ChangeTodo,
    ChangeTodoHandler,
    FindOpenTodoHandler,
    ListTodosHandler,
    TodoAction,
    TodoListView,
    TodoView,
)
from work_assistant.modules.todos.domain.todo import MAX_TITLE, TodoSource
from work_assistant.shared_kernel.application.mcp_tools import McpTool


class TodoOut(BaseModel):
    id: str
    title: str
    status: str
    priority: str
    due_date: date
    overdue: bool
    tags: list[str]
    links: list[str]

    @staticmethod
    def of(view: TodoView) -> "TodoOut":
        return TodoOut(
            id=view.id,
            title=view.title,
            status=view.status.value,
            priority=view.priority.value,
            due_date=view.due_date,
            overdue=view.overdue,
            tags=list(view.tags),
            links=[r.url for r in view.links if r.url],
        )


class AddInput(BaseModel):
    text: str = Field(
        min_length=1,
        max_length=MAX_TITLE + 200,
        description=(
            "The todo in quick-add syntax: priority !low/!med/!high/!urgent, #tag, due date "
            "@today/@tomorrow/@mon…@sun/@YYYY-MM-DD (default today). Jira keys (CET-88) and "
            "PR URLs become links."
        ),
        examples=["Review CET-88 !high #reviews @tomorrow"],
    )


class ListInput(BaseModel):
    view: TodoListView = Field(
        default=TodoListView.TODAY,
        description="today (open, overdue first), upcoming, overdue, or done (done today)",
    )


class TodoListOut(BaseModel):
    todos: list[TodoOut]


class CompleteInput(BaseModel):
    todo: str = Field(
        min_length=1,
        max_length=MAX_TITLE,
        description="The todo's id, or (part of) its title if only one open todo matches.",
    )


def todo_tools(
    *,
    add: AddTodoHandler,
    list_todos: ListTodosHandler,
    find: FindOpenTodoHandler,
    change: ChangeTodoHandler,
) -> Sequence[McpTool]:
    async def add_todo(params: AddInput) -> TodoOut:
        return TodoOut.of(await add(params.text, source=TodoSource.MCP))

    async def list_view(params: ListInput) -> TodoListOut:
        return TodoListOut(todos=[TodoOut.of(t) for t in await list_todos(params.view)])

    async def complete(params: CompleteInput) -> TodoOut:
        todo = await find(params.todo)
        return TodoOut.of(await change(ChangeTodo(todo.id, TodoAction.COMPLETE)))

    return [
        McpTool(
            name="todos_add",
            title="Add a todo",
            description="Add a todo to the user's Work Assistant list (today by default).",
            input_model=AddInput,
            handler=add_todo,
        ),
        McpTool(
            name="todos_list",
            title="List todos",
            description="The user's todos: today (default), upcoming, overdue or done today.",
            input_model=ListInput,
            handler=list_view,
            read_only=True,
        ),
        McpTool(
            name="todos_complete",
            title="Complete a todo",
            description="Mark one open todo as done, by id or by a unique part of its title.",
            input_model=CompleteInput,
            handler=complete,
        ),
    ]
