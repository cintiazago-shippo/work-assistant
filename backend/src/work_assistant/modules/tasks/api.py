"""Public facade: the only file other modules may import from this module.

Expose read-only DTOs and query functions here; never domain objects or repositories.
"""

from datetime import datetime
from typing import Protocol

from work_assistant.modules.tasks.application.done import DoneTask
from work_assistant.modules.tasks.application.local_repos import LocalClone
from work_assistant.modules.tasks.application.use_cases import TaskView
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "LOCAL_REPOS",
    "TASKS_DONE",
    "DoneTask",
    "LocalClone",
    "LocalRepos",
    "TaskView",
    "TasksDone",
]


class TasksDone(Protocol):
    async def __call__(self, start: datetime, end: datetime) -> list[DoneTask]:
        """Tasks done in ``[start, end)``, newest first, with their Jira key and PRs
        (Impact, S3.5.2). Read-only."""
        ...


TASKS_DONE = FacadeKey[TasksDone]("tasks.done")


class LocalRepos(Protocol):
    async def __call__(self, *, refresh: bool = False) -> list[LocalClone]:
        """The git clones under ``WA_REPOS_ROOT`` (M3-D3), as Tasks scans them (S6.3)."""
        ...


LOCAL_REPOS = FacadeKey[LocalRepos]("tasks.local_repos")
