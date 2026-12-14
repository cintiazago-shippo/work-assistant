"""Public facade: the only file other modules may import from this module.

Expose read-only DTOs and query functions here; never domain objects or repositories.
"""

from work_assistant.modules.tasks.application.use_cases import TaskView

__all__ = ["TaskView"]
