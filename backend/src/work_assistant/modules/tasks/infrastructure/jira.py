"""Jira tickets through the integrations platform's ``JIRA`` facade (Atlassian MCP, read-only).

Tasks only reads Jira: there is no method here that could change a ticket (M3-D11).
"""

from work_assistant.modules.tasks.application.ports import JiraTicket
from work_assistant.platform.integrations.api import JIRA
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation


class IntegrationsJiraTickets:
    """Implements ``JiraTickets``; the facade is resolved on each call."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def ticket(self, key: str) -> JiraTicket:
        try:
            jira = self._facades.get(JIRA)
        except FacadeNotAvailable:
            raise InvariantViolation("integrations are off, so Jira can't be read") from None
        issue = await jira.issue(key)
        return JiraTicket(
            key=issue.key,
            url=issue.url,
            summary=issue.summary,
            description_md=issue.description_md,
            status=issue.status or None,
            issue_type=issue.issue_type,
            priority=issue.priority,
            project=issue.project,
            parent_key=issue.parent_key,
            labels=issue.labels,
            components=issue.components,
        )
