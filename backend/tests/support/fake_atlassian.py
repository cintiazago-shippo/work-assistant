"""A fake Atlassian MCP server (S2.7): the S2.5 fake OAuth server with Jira-like tools.
Tools answer ``{"data": …}`` like Atlassian's; none carry ``readOnlyHint`` (so read-only
relies on names, M2-D17). Calls are recorded in ``CALLS``."""

import json
import re
from datetime import date, timedelta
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


def last_month(day: int) -> str:
    """A day of last month (Jira's resolution time format), so fixtures stay in range."""
    first = date.today().replace(day=1)
    d = (first - timedelta(days=1)).replace(day=day)
    return f"{d.isoformat()}T15:00-0300"


def _done(
    key: str,
    summary: str,
    issue_type: str,
    resolved_day: int,
    *,
    assignee: str,
    copilots: list[str],
    mine: bool,
    points: float | None = None,
    parent: str | None = None,
    epic_link: str | None = None,
) -> dict[str, Any]:
    custom: dict[str, Any] = {
        "Copilot": {"id": "customfield_11380", "value": [{"displayName": c} for c in copilots]},
        "Story point estimate": {"id": "customfield_10016", "value": points},
    }
    if epic_link:
        custom["Epic Link"] = {"id": "customfield_10009", "value": epic_link}
    fields: dict[str, Any] = {
        "summary": summary,
        "status": {"name": "Done", "statusCategory": {"name": "Done"}},
        "assignee": {"displayName": assignee},
        "priority": {"name": "High"},
        "issuetype": {"name": issue_type},
        "project": {"key": key.split("-", maxsplit=1)[0]},
        "labels": [],
        "updated": last_month(resolved_day),
        "resolutiondate": last_month(resolved_day),
        "customFields": custom,
    }
    if parent:
        fields["parent"] = {"key": parent, "fields": {"summary": "Royal Mail webhooks"}}
    return {"key": key, "fields": fields, "_mine": mine}


ME = "Cintia Oliveira Zago"
#: Done last month (S3.5.2): mine as assignee, as Copilot (an Epic too), and one by someone
#: else that only a PR of mine mentions.
DONE = [
    _done("ATP-9000", "Royal Mail webhooks", "Epic", 20, assignee="Ana", copilots=[ME], mine=True),
    _done(
        "ATP-9001",
        "Parse Royal Mail events",
        "Task",
        12,
        assignee=ME,
        copilots=[],
        mine=True,
        points=3,
        epic_link="ATP-9000",
    ),
    _done(
        "ATP-9002",
        "Retry webhook deliveries",
        "Story",
        15,
        assignee="Ana",
        copilots=[ME],
        mine=True,
        parent="ATP-9000",
    ),
    _done(
        "CET-77",
        "Zone rates in the rating service",
        "Task",
        13,
        assignee="Bob",
        copilots=[],
        mine=False,
    ),
]


def _matching(jql: str) -> list[dict[str, Any]]:
    """Enough JQL for the import's queries: ``key in (…)``, and the mine + resolved window."""
    keys = re.search(r"key in \(([^)]*)\)", jql)
    if keys:
        wanted = {k.strip().strip('"') for k in keys.group(1).split(",")}
        return [i for i in DONE if i["key"] in wanted]
    start = re.search(r'resolved >= "([0-9-]+)"', jql)
    end = re.search(r'resolved < "([0-9-]+)"', jql)
    copilot = "cf[" in jql

    def who(i: dict[str, Any]) -> bool:
        f = i["fields"]
        if copilot:
            return any(c.get("displayName") == ME for c in f["customFields"]["Copilot"]["value"])
        return bool(f["assignee"] and f["assignee"]["displayName"] == ME)

    return [
        i
        for i in DONE
        if who(i)
        and (not start or i["fields"]["resolutiondate"][:10] >= start.group(1))
        and (not end or i["fields"]["resolutiondate"][:10] < end.group(1))
    ]


def _public(issue: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in issue.items() if not k.startswith("_")}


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
        done = next((i for i in DONE if i["key"] == issueIdOrKey), None)
        if done is not None:
            return json.dumps({"data": _public(done)})
        if issueIdOrKey != "CET-88":
            raise ToolError(f"Issue does not exist or you do not have permission: {issueIdOrKey}")
        return json.dumps({"data": CET_88})

    @mcp.tool(name="listJiraIssueComments")
    def list_comments(
        cloudId: str,  # noqa: N803
        issueIdOrKey: str,  # noqa: N803
        maxResults: int = 20,  # noqa: N803
        orderBy: str = "-created",  # noqa: N803
        responseContentFormat: str = "markdown",  # noqa: N803
    ) -> str:
        """An issue's comments (S6.2)."""
        CALLS.append(("listJiraIssueComments", {"issueIdOrKey": issueIdOrKey}))
        comments = (
            [{"author": {"displayName": "Ana Souza"}, "body": "Seen since the 10:35 deploy.",
              "created": "2026-12-21T10:50:00.000+0000"}]
            if issueIdOrKey == "CET-88" else []
        )  # fmt: skip
        return json.dumps({"data": {"comments": comments}})

    @mcp.tool(name="searchJiraIssuesUsingJql")
    def search(
        cloudId: str,  # noqa: N803
        jql: str,
        maxResults: int = 50,  # noqa: N803
        view: str = "compact",
        nextPageToken: str | None = None,  # noqa: N803
    ) -> str:
        """Search Jira."""
        CALLS.append(("searchJiraIssuesUsingJql", {"cloudId": cloudId, "jql": jql}))
        if "statusCategory = Done" in jql or "key in (" in jql:
            issues = [_public(i) for i in _matching(jql)]
        elif "reporter = currentUser()" in jql:  # where custom fields are looked for
            issues = [_public(DONE[1])]
        else:
            issues = OPEN
        return json.dumps({"data": {"isLast": True, "issues": issues}})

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
