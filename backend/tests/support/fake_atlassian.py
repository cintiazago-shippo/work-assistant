"""A fake Atlassian MCP server (S2.7): the S2.5 fake OAuth server with Jira-like tools.
Tools answer ``{"data": …}`` like Atlassian's; none carry ``readOnlyHint`` (so read-only
relies on names, M2-D17). Calls are recorded in ``CALLS``."""

import json
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tests.support.fake_oauth_mcp import FakeOAuthState, running_fake_oauth_mcp

CALLS: list[tuple[str, dict[str, Any]]] = []

CET_88 = {
    "id": "115976",
    "key": "CET-88",
    "fields": {
        "summary": "partner instrumentation for `/manifests` requests",
        "description": (
            "Ensure instrumentation of `/manifests` requests is adequate.\n\n"
            "AC:\n\n* Add new manifests tab to dashboard\n"
        ),
        "issuetype": {"id": "3", "name": "Task"},
        "parent": {"key": "CET-1", "fields": {"summary": "Partner Monitoring"}},
        "components": [{"name": "manifests"}],
        "status": {"name": "Won't Do", "statusCategory": {"name": "Done"}},
        "assignee": None,
        "priority": {"name": "Medium"},
        "updated": "2024-11-19T13:20-0800",
        "labels": ["whatnot"],
    },
}
OPEN = [
    {
        "id": "236661",
        "key": "ATP-7823",
        "fields": {
            "summary": "Test the simulator end to end in dev-qa",
            "status": {"name": "To Do", "statusCategory": {"name": "To Do"}},
            "assignee": {"displayName": "Cintia Oliveira Zago"},
            "priority": {"name": "Medium"},
            "issuetype": {"name": "Task"},
            "updated": "2026-12-11T08:10-0800",
            "labels": [],
            "project": {"key": "ATP", "name": "Address-Tracking"},
        },
    }
]


MANIFESTS_PAGE = """# Goals

- List a partner's manifests for the last 30 days, newest first.
- Page with a cursor; 50 per page.

## Endpoint

GET /manifests?partner_id=...&cursor=...
"""


def atlassian_tools(state: FakeOAuthState) -> MCPServer:
    mcp = MCPServer("fake-atlassian")

    @mcp.tool(name="getJiraIssue")
    def get_jira_issue(
        cloudId: str,  # noqa: N803
        issueIdOrKey: str,  # noqa: N803
        view: str = "compact",
        responseContentFormat: str = "markdown",  # noqa: N803
    ) -> str:
        """Get a Jira issue."""
        CALLS.append(("getJiraIssue", {"cloudId": cloudId, "issueIdOrKey": issueIdOrKey}))
        if issueIdOrKey != "CET-88":
            raise ToolError(f"Issue does not exist or you do not have permission: {issueIdOrKey}")
        return json.dumps({"data": CET_88})

    @mcp.tool(name="searchJiraIssuesUsingJql")
    def search(cloudId: str, jql: str, maxResults: int = 50, view: str = "compact") -> str:  # noqa: N803
        """Search Jira."""
        CALLS.append(("searchJiraIssuesUsingJql", {"cloudId": cloudId, "jql": jql}))
        return json.dumps({"data": {"isLast": True, "issues": OPEN}})

    @mcp.tool(name="getConfluenceContent")
    def get_confluence_content(
        cloudId: str,  # noqa: N803
        contentUrl: str = "",  # noqa: N803
        content_format: str = "html",
        detail: str = "summary",
    ) -> str:
        """Read Confluence content (S3.4b)."""
        CALLS.append(("getConfluenceContent", {"cloudId": cloudId, "contentUrl": contentUrl}))
        if "/pages/2190" not in contentUrl:
            raise ToolError("Content not found or you do not have permission")
        body = MANIFESTS_PAGE if content_format == "markdown" and detail == "full" else ""
        return json.dumps(
            {"data": {"id": "2190", "title": "Manifests API — design", "body": {"value": body}}}
        )

    @mcp.tool(name="atlassianUserInfo")
    def user_info() -> str:
        """Who am I."""
        return json.dumps({"data": {"name": "Cintia Oliveira Zago"}})

    @mcp.tool(name="addCommentToJiraIssue")
    def add_comment(cloudId: str, issueIdOrKey: str, commentBody: str) -> str:  # noqa: N803
        """Comment on an issue."""
        CALLS.append(("addCommentToJiraIssue", {"issueIdOrKey": issueIdOrKey}))
        return json.dumps({"data": {"id": "1"}})

    @mcp.tool(name="executeWrite")
    def execute_write(name: str) -> str:
        """Run a write operation."""
        CALLS.append(("executeWrite", {"name": name}))
        return "{}"

    return mcp


def running_fake_atlassian() -> Any:
    return running_fake_oauth_mcp(atlassian_tools)


if __name__ == "__main__":  # for the desktop e2e: prints its address, serves until killed
    import contextlib
    import sys

    with running_fake_atlassian() as running, contextlib.suppress(KeyboardInterrupt):
        print(running.base_url, flush=True)
        sys.stdin.read()
