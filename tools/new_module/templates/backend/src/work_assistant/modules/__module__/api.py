"""Public facade: the only file other modules may import from this module.

Expose read-only DTOs and query functions here; never domain objects or repositories.
"""

from work_assistant.modules.{{module}}.application.use_cases import {{Entity}}View

__all__ = ["{{Entity}}View"]
