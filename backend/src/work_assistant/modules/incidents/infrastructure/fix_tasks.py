"""``FixTasks`` over Tasks' ``FIX_TASKS`` facade (S6.4, INC-FR-07)."""

from work_assistant.modules.incidents.application.ports import FixTaskDraft, FixTaskRef
from work_assistant.modules.tasks.api import FIX_TASKS, FixTaskRequest
from work_assistant.modules.tasks.api import FixTasks as TasksFacade
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef


class TasksFixTasks:
    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    def _tasks(self) -> TasksFacade:
        try:
            return self._facades.get(FIX_TASKS)
        except FacadeNotAvailable as e:
            raise InvariantViolation("the Tasks section isn't available") from e

    async def create(self, draft: FixTaskDraft) -> FixTaskRef:
        repo = draft.repo
        made = await self._tasks().create(
            FixTaskRequest(
                title=draft.title,
                description_md=draft.description_md,
                origin=WorkItemRef("incidents", "investigation", draft.investigation_id),
                note=draft.note,
                jira_key=draft.jira_key,
                jira_url=draft.jira_url,
                repo_path=repo.path if repo else None,
                repo_name=repo.name if repo else None,
                repo_base_branch=repo.base_branch if repo else None,
            )
        )
        return FixTaskRef(made.task_id, made.title, made.status, made.existing)

    async def status(self, task_id: str) -> FixTaskRef | None:
        try:
            tasks = self._facades.get(FIX_TASKS)
        except FacadeNotAvailable:
            return None
        found = await tasks.status(task_id)
        return None if found is None else FixTaskRef(found.task_id, found.title, found.status)

    async def add_note(self, task_id: str, note: str) -> None:
        try:
            tasks = self._facades.get(FIX_TASKS)
        except FacadeNotAvailable:
            return
        await tasks.add_note(task_id, note)
