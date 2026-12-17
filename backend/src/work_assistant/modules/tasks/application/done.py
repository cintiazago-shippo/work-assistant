"""``TASKS_DONE``: tasks done in a period, for Impact (S3.5.2). Read-only."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.tasks.application.ports import TasksUnitOfWork
from work_assistant.modules.tasks.domain.task import Task
from work_assistant.shared_kernel.domain.values import OutcomeKind

_PR_URL = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)")
_PR_KEY = re.compile(r"^[\w.-]+/[\w.-]+#\d+$")


@dataclass(frozen=True)
class DoneTask:
    id: str
    title: str
    done_at: datetime
    jira_key: str | None
    #: Its PR outcomes as ``owner/repo#n``.
    prs: tuple[str, ...]


def pr_refs(task: Task) -> tuple[str, ...]:
    found: dict[str, None] = {}
    for item in task.outcomes:
        outcome = item.outcome
        if outcome.kind is not OutcomeKind.PULL_REQUEST or outcome.ref is None:
            continue
        if _PR_KEY.match(outcome.ref.key):
            found.setdefault(outcome.ref.key, None)
        elif match := _PR_URL.search(outcome.ref.url or ""):
            found.setdefault(f"{match[1]}/{match[2]}#{match[3]}", None)
    return tuple(found)


class TasksDoneHandler:
    def __init__(self, *, uow: Callable[[], TasksUnitOfWork]) -> None:
        self._uow = uow

    async def __call__(self, start: datetime, end: datetime) -> list[DoneTask]:
        async with self._uow() as uow:
            found = await uow.tasks.done_between(start, end)
        return [
            DoneTask(
                id=str(t.id),
                title=t.title,
                done_at=t.done_at or t.updated_at,
                jira_key=t.jira.key if t.jira else None,
                prs=pr_refs(t),
            )
            for t in found
        ]
