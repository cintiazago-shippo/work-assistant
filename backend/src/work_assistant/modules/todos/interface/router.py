"""HTTP adapter of the todos module (specs/05: custom actions use ``:verb``)."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status
from pydantic import BaseModel, Field

from work_assistant.modules.todos.application.use_cases import (
    AddTodoHandler,
    ChangeTodo,
    ChangeTodoHandler,
    EditTodo,
    EditTodoHandler,
    GetTodoHandler,
    ListTodosHandler,
    MoveOverdueToTodayHandler,
    MoveTodo,
    MoveTodoHandler,
    ParsedTodo,
    ParseQuickAddHandler,
    SummarizeTodosHandler,
    TodoAction,
    TodoListView,
    TodoView,
)
from work_assistant.modules.todos.domain.todo import MAX_NOTES, MAX_TITLE, TodoSource, TodoStatus
from work_assistant.shared_kernel.domain.values import ExternalRef, ExternalSystem, Priority

IfMatch = Annotated[int | None, Header(description="Version the change is based on")]

# ----------------------------------------------------------------------------- schemas


class LinkResponse(BaseModel):
    system: ExternalSystem
    key: str
    url: str | None

    @staticmethod
    def of(ref: ExternalRef) -> "LinkResponse":
        return LinkResponse(system=ref.system, key=ref.key, url=ref.url)


class TodoResponse(BaseModel):
    id: str
    title: str
    notes: str | None
    status: TodoStatus
    priority: Priority
    due_date: date
    overdue: bool
    tags: list[str]
    links: list[LinkResponse]
    created_at: datetime
    completed_at: datetime | None
    deleted: bool
    version: int
    #: null: typed in the app; "mcp": added through the app's MCP server (M2-D18).
    source: TodoSource | None = None
    #: 1-3 when it is one of today's top 3 from the daily review (S4.4).
    top3_rank: int | None = None

    @staticmethod
    def of(view: TodoView) -> "TodoResponse":
        return TodoResponse(
            **{
                **view.__dict__,
                "tags": list(view.tags),
                "links": [LinkResponse.of(r) for r in view.links],
            }
        )


class TodoList(BaseModel):
    items: list[TodoResponse]


class QuickAddRequest(BaseModel):
    text: str = Field(
        min_length=1,
        max_length=MAX_TITLE + 200,
        examples=["Review CET-88 !high #reviews @tomorrow"],
    )


class ParsedTodoResponse(BaseModel):
    title: str
    priority: Priority
    tags: list[str]
    due_date: date
    links: list[LinkResponse]

    @staticmethod
    def of(parsed: ParsedTodo) -> "ParsedTodoResponse":
        return ParsedTodoResponse(
            title=parsed.title,
            priority=parsed.priority,
            tags=list(parsed.tags),
            due_date=parsed.due_date,
            links=[LinkResponse.of(r) for r in parsed.links],
        )


class EditTodoRequest(BaseModel):
    """Only the fields present are changed. ``notes: null`` clears the notes."""

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    notes: str | None = Field(default=None, max_length=MAX_NOTES)
    priority: Priority | None = None
    tags: list[str] | None = None
    due_date: date | None = None


class MoveTodoRequest(BaseModel):
    """The neighbours in the list as shown; null = start / end of the list."""

    after_id: str | None = None
    before_id: str | None = None


class TodoSummaryResponse(BaseModel):
    open_today: int
    overdue: int
    done_today: int


class MovedCount(BaseModel):
    moved: int


# ----------------------------------------------------------------------------- routes


def build_router(
    *,
    parse: ParseQuickAddHandler,
    add: AddTodoHandler,
    edit: EditTodoHandler,
    change: ChangeTodoHandler,
    move: MoveTodoHandler,
    move_overdue: MoveOverdueToTodayHandler,
    list_todos: ListTodosHandler,
    get: GetTodoHandler,
    summarize: SummarizeTodosHandler,
) -> APIRouter:
    router = APIRouter()

    @router.get("", response_model=TodoList, operation_id="listTodos")
    async def list_items(
        view: Annotated[TodoListView, Query()] = TodoListView.TODAY,
    ) -> TodoList:
        """Today (overdue first), upcoming, overdue, or done today (TOD-FR-02)."""
        return TodoList(items=[TodoResponse.of(v) for v in await list_todos(view)])

    @router.post(
        "",
        status_code=status.HTTP_201_CREATED,
        response_model=TodoResponse,
        operation_id="addTodo",
    )
    async def add_item(body: QuickAddRequest) -> TodoResponse:
        """Quick add: `!priority`, `#tag`, `@date`, Jira keys and PR links (TOD-FR-01)."""
        return TodoResponse.of(await add(body.text))

    @router.post(":parse", response_model=ParsedTodoResponse, operation_id="parseTodo")
    async def parse_item(body: QuickAddRequest) -> ParsedTodoResponse:
        """Preview what a quick-add line would create, without creating it."""
        return ParsedTodoResponse.of(await parse(body.text))

    @router.post(
        ":move-overdue-to-today", response_model=MovedCount, operation_id="moveOverdueToToday"
    )
    async def move_overdue_to_today() -> MovedCount:
        return MovedCount(moved=await move_overdue())

    @router.get("/summary", response_model=TodoSummaryResponse, operation_id="getTodoSummary")
    async def summary() -> TodoSummaryResponse:
        return TodoSummaryResponse(**(await summarize()).__dict__)

    @router.get("/{todo_id}", response_model=TodoResponse, operation_id="getTodo")
    async def get_item(todo_id: str) -> TodoResponse:
        return TodoResponse.of(await get(todo_id))

    @router.patch("/{todo_id}", response_model=TodoResponse, operation_id="editTodo")
    async def edit_item(
        todo_id: str, body: EditTodoRequest, if_match: IfMatch = None
    ) -> TodoResponse:
        sent = body.model_fields_set
        view = await edit(
            EditTodo(
                todo_id=todo_id,
                title=body.title,
                notes=body.notes,
                clear_notes="notes" in sent and body.notes is None,
                priority=body.priority,
                tags=None if body.tags is None else tuple(body.tags),
                due_date=body.due_date,
                expected_version=if_match,
            )
        )
        return TodoResponse.of(view)

    @router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteTodo")
    async def delete_item(todo_id: str, if_match: IfMatch = None) -> Response:
        """Soft delete: `:restore` undoes it for a week (TOD-FR-03)."""
        await change(ChangeTodo(todo_id, TodoAction.DELETE, if_match))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    def action_route(action: TodoAction, operation_id: str, summary: str) -> None:
        async def run(todo_id: str, if_match: IfMatch = None) -> TodoResponse:
            return TodoResponse.of(await change(ChangeTodo(todo_id, action, if_match)))

        router.add_api_route(
            f"/{{todo_id}}:{action.value}",
            run,
            methods=["POST"],
            response_model=TodoResponse,
            operation_id=operation_id,
            summary=summary,
        )

    action_route(TodoAction.COMPLETE, "completeTodo", "Check a todo")
    action_route(TodoAction.REOPEN, "reopenTodo", "Uncheck a done (or dropped) todo")
    action_route(TodoAction.DROP, "dropTodo", "Decide not to do it")
    action_route(TodoAction.RESTORE, "restoreTodo", "Undo a delete")

    @router.post("/{todo_id}:move", response_model=TodoResponse, operation_id="moveTodo")
    async def move_item(
        todo_id: str, body: MoveTodoRequest, if_match: IfMatch = None
    ) -> TodoResponse:
        """Reorder: place the todo between two neighbours (TOD-FR-03)."""
        view = await move(
            MoveTodo(
                todo_id, after_id=body.after_id, before_id=body.before_id, expected_version=if_match
            )
        )
        return TodoResponse.of(view)

    return router
