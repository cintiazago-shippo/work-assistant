"""Public facade of the integrations platform: the only file other contexts may import.

``MCP_SERVERS`` gives the MCP servers that are connected now (for the New run form) and
resolves a run's servers with their secrets for the agent runtime (M2-D13).
"""

from collections.abc import Sequence
from typing import Protocol

from work_assistant.platform.integrations.application.ports import (
    ChangedFile,
    Check,
    ConfluenceGateway,
    ConfluencePage,
    GitHubFile,
    GitHubGateway,
    GitHubIssue,
    GitHubNotConnected,
    GitHubRateLimited,
    GitHubReviewWriter,
    GitHubUser,
    JiraComment,
    JiraFields,
    JiraGateway,
    JiraIssue,
    JiraNotConnected,
    McpReader,
    McpSourceUnavailable,
    McpToolError,
    McpToolRefused,
    PostedReview,
    PullRequest,
    PullRequestComment,
    PullRequestCommit,
    PullRequestSummary,
    Review,
    ReviewLineComment,
    WebPage,
    WebPages,
)
from work_assistant.platform.integrations.application.use_cases import (
    ResolvedServer,
    ResolvedServers,
    ServerSummary,
)
from work_assistant.platform.integrations.domain.connection import (
    ConnectionChecked,
    ConnectionRemoved,
)
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "CONFLUENCE",
    "GITHUB",
    "GITHUB_REVIEW_WRITER",
    "JIRA",
    "MCP_READER",
    "MCP_SERVERS",
    "WEB",
    "ChangedFile",
    "Check",
    "ConfluenceGateway",
    "ConfluencePage",
    "ConnectionChecked",
    "ConnectionRemoved",
    "GitHubFile",
    "GitHubGateway",
    "GitHubIssue",
    "GitHubNotConnected",
    "GitHubRateLimited",
    "GitHubReviewWriter",
    "GitHubUser",
    "JiraComment",
    "JiraFields",
    "JiraGateway",
    "JiraIssue",
    "JiraNotConnected",
    "McpReader",
    "McpServers",
    "McpSourceUnavailable",
    "McpToolError",
    "McpToolRefused",
    "PostedReview",
    "PullRequest",
    "PullRequestComment",
    "PullRequestCommit",
    "PullRequestSummary",
    "ResolvedServer",
    "ResolvedServers",
    "Review",
    "ReviewLineComment",
    "ServerSummary",
    "WebPage",
    "WebPages",
]


class McpServers(Protocol):
    async def connected(self) -> list[ServerSummary]:
        """Enabled servers whose last check connected, by name."""
        ...

    async def resolve(self, names: Sequence[str], run_id: str | None = None) -> ResolvedServers:
        """The usable servers among ``names``, with their secret values; the others are
        listed in ``skipped`` with the reason. Servers that sign in get a proxy URL valid
        for ``run_id`` until ``release(run_id)`` (M2-D15)."""
        ...

    async def release(self, run_id: str) -> None:
        """The run ended: close its proxy URLs."""
        ...


MCP_SERVERS = FacadeKey[McpServers]("integrations.mcp_servers")

#: Jira through Atlassian's MCP server and the app's sign-in (S2.7): an issue, my open ones.
JIRA = FacadeKey[JiraGateway]("integrations.jira")

#: Read-only calls to an incident source's MCP server — New Relic, incident.io, Slack (S6.2,
#: INC-NFR-02): only tools that read are called.
MCP_READER = FacadeKey[McpReader]("integrations.mcp_reader")

#: GitHub's REST API with the gh login (S2.6): who I am, PRs, my review requests, checks.
GITHUB = FacadeKey[GitHubGateway]("integrations.github")

#: The only GitHub writes: a PR review I posted from the preview (S5.5, SEC-NFR-16). Only the
#: reviews module uses it, never agents or the MCP server.
GITHUB_REVIEW_WRITER = FacadeKey[GitHubReviewWriter]("integrations.github_review_writer")

#: Confluence pages as markdown through the same Atlassian sign-in, read-only (S3.4b).
CONFLUENCE = FacadeKey[ConfluenceGateway]("integrations.confluence")

#: Public web pages as text, no sign-in (S3.4b).
WEB = FacadeKey[WebPages]("integrations.web")
