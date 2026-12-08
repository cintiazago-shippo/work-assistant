"""How automatic goals count (PRF-FR-02). Pure functions over activity facts."""

from collections.abc import Iterable

TODO_COMPLETED = "todos.todo_completed"
TODO_REOPENED = "todos.todo_reopened"
#: Activity kinds that can change a "close N todos" goal.
TODO_KINDS = (TODO_COMPLETED, TODO_REOPENED)


def count_closed_todos(entries: Iterable[tuple[str, str]]) -> int:
    """Todos completed in a period and not reopened afterwards in it.

    ``entries`` are ``(kind, todo id)`` in the order they happened. Checking, unchecking and
    checking again counts once; a todo reopened in a later period still counted here.
    """
    closed: dict[str, bool] = {}
    for kind, todo_id in entries:
        if kind == TODO_COMPLETED:
            closed[todo_id] = True
        elif kind == TODO_REOPENED and todo_id in closed:
            closed[todo_id] = False
    return sum(closed.values())
