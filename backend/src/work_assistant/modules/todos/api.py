"""Public facade of the todos module: the only file other modules may import from it.

Other modules react to todos through its events (``Todos.*``); goals count completions
through the activity log, so there are no queries to offer yet.
"""

from work_assistant.modules.todos.domain.todo import TodoCompleted, TodoReopened

__all__ = ["TodoCompleted", "TodoReopened"]
