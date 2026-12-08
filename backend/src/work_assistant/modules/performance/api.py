"""Public facade of the performance module: the only file other modules may import from it.

The dashboard (S1.7) reads goals through the HTTP API; other modules react to
``Performance.GoalProgressed`` and ``Performance.GoalAchieved``.
"""

from work_assistant.modules.performance.domain.goal import GoalAchieved, GoalProgressed

__all__ = ["GoalAchieved", "GoalProgressed"]
