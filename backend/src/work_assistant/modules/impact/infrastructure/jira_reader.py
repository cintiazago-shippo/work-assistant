"""``JiraReader`` over the integrations ``JIRA`` facade: the app's Atlassian sign-in, reads
only (IMP-NFR-01, SEC-NFR-14)."""

from collections.abc import Awaitable, Callable, Sequence
from datetime import date, timedelta

from work_assistant.modules.impact.application.ports import JiraUnavailable, Ticket
from work_assistant.platform.integrations.api import (
    JIRA,
    JiraFields,
    JiraGateway,
    JiraIssue,
    JiraNotConnected,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

DONE = "statusCategory = Done"


class FacadeJiraReader:
    """Implements ``JiraReader``. The Copilot and points fields are found by name once per
    app run (M3.5-D12, D13)."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades
        self._fields: JiraFields | None = None

    @property
    def _jira(self) -> JiraGateway:
        return self._facades.get(JIRA)

    async def done_by_me(self, first: date, last: date, *, as_copilot: bool) -> list[Ticket]:
        window = f'resolved >= "{first}" AND resolved < "{last + timedelta(days=1)}"'
        if as_copilot:
            fields = await self._known_fields()
            if fields.copilot is None:
                return []
            who = f"cf[{fields.copilot.removeprefix('customfield_')}] = currentUser()"
        else:
            who = "assignee = currentUser()"
        jql = f"{who} AND {DONE} AND {window} ORDER BY resolved DESC"
        return [_ticket(i) for i in await _guard(lambda: self._jira.search(jql))]

    async def existing(self, keys: Sequence[str]) -> list[Ticket]:
        if not keys:
            return []
        listed = ", ".join(f'"{k}"' for k in keys)
        jql = f"key in ({listed})"
        try:
            return [_ticket(i) for i in await _guard(lambda: self._jira.search(jql))]
        except JiraUnavailable as error:
            # Jira refuses the whole search when one key's project doesn't exist: ask one by one
            if "does not exist" not in str(error) and "project" not in str(error).lower():
                raise
            found = [await self.issue(k) for k in keys]
            return [t for t in found if t is not None]

    async def issue(self, key: str) -> Ticket | None:
        try:
            return _ticket(await _guard(lambda: self._jira.issue(key)))
        except NotFound:
            return None

    async def _known_fields(self) -> JiraFields:
        if self._fields is None:
            self._fields = await _guard(self._jira.fields)
        return self._fields


def _ticket(i: JiraIssue) -> Ticket:
    return Ticket(
        key=i.key,
        url=i.url,
        title=i.summary,
        issue_type=i.issue_type or "Task",
        priority=i.priority,
        points=i.points,
        project=i.project or i.key.split("-", 1)[0],
        status_category=i.status_category,
        created_at=None,
        resolved_at=i.resolved_at,
        assignee=i.assignee or "",
        parent_key=i.parent_key,
        parent_title=i.parent_summary,
        epic_link=i.epic_link,
        description=i.description_md,
    )


async def _guard[T](call: Callable[[], Awaitable[T]]) -> T:
    try:
        return await call()
    except JiraNotConnected as error:
        raise JiraUnavailable(str(error)) from None
    except InvariantViolation as error:
        raise JiraUnavailable(str(error)) from None
