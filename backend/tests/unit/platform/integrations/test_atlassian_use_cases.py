"""Atlassian connect and the Jira service (S2.7, M2-D17)."""

from collections.abc import Mapping
from datetime import timedelta

import pytest

from tests.support.fake_atlassian import CET_88, OPEN
from tests.unit.platform.integrations.test_use_cases import World
from work_assistant.platform.integrations.application.atlassian import (
    AtlassianConfig,
    ConnectAtlassianHandler,
    JiraService,
)
from work_assistant.platform.integrations.application.ports import (
    JiraNotConnected,
    McpToolError,
    OAuthTarget,
    ProbeOutcome,
)
from work_assistant.platform.integrations.application.use_cases import AddServer
from work_assistant.platform.integrations.domain.connection import HealthStatus
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound

CONFIG = AtlassianConfig("https://mcp.atlassian.com/v2/mcp", "https://shippo.atlassian.net")


class FakeCaller:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Mapping[str, object]]] = []

    async def call(
        self, target: OAuthTarget, tool: str, arguments: Mapping[str, object], **_: object
    ) -> object:
        self.calls.append((tool, arguments))
        if tool == "getJiraIssue":
            if arguments["issueIdOrKey"] != "CET-88":
                raise McpToolError("Issue does not exist or you do not have permission")
            return {"data": CET_88}
        return {"data": {"issues": OPEN, "isLast": True}}


@pytest.fixture
def world() -> World:
    return World()


def connect(world: World) -> ConnectAtlassianHandler:
    return ConnectAtlassianHandler(
        uow=world.uow, clock=world.clock, checks=world.checks, config=CONFIG
    )


async def connected_jira(world: World) -> tuple[JiraService, FakeCaller]:
    view = (await connect(world)()).server
    assert view is not None
    await world.check(view.id)
    caller = FakeCaller()
    return JiraService(uow=world.uow, caller=caller, config=CONFIG), caller


async def test_connect_adds_a_read_only_oauth_server(world: World) -> None:
    status = await connect(world)()
    assert status.server is not None
    assert (status.server.name, status.server.oauth, status.server.read_only) == (
        "atlassian",
        True,
        True,
    )
    assert status.site_url == "https://shippo.atlassian.net"


async def test_connect_adopts_an_imported_v1_server(world: World) -> None:
    old = await world.add(
        AddServer(name="jira", transport="sse", url="https://mcp.atlassian.com/v1/sse")
    )
    status = await connect(world)()
    assert status.server is not None
    assert status.server.id == old.id
    assert (status.server.transport, status.server.url) == ("http", CONFIG.mcp_url)
    assert len(await world.list()) == 1


async def test_connect_refuses_another_server_called_atlassian(world: World) -> None:
    await world.add(AddServer(name="atlassian", transport="http", url="https://example.com/mcp"))
    with pytest.raises(InvariantViolation, match="isn't Atlassian's"):
        await connect(world)()


async def test_jira_issue_parsing(world: World) -> None:
    jira, caller = await connected_jira(world)
    issue = await jira.issue(" cet-88 ")
    assert (issue.key, issue.summary[:7], issue.status_category, issue.labels) == (
        "CET-88",
        "partner",
        "Done",
        ("whatnot",),
    )
    assert issue.assignee is None
    assert issue.updated_at is not None
    assert issue.updated_at.utcoffset() == -timedelta(hours=8)
    assert caller.calls[0] == (
        "getJiraIssue",
        {
            "cloudId": "shippo.atlassian.net",
            "issueIdOrKey": "CET-88",
            "view": "evidence",
            "responseContentFormat": "markdown",
        },
    )
    # S3.1: what Tasks imports (M3-D10).
    assert issue.description_md is not None
    assert issue.description_md.startswith("Ensure instrumentation")
    assert (issue.issue_type, issue.parent_key, issue.components) == (
        "Task",
        "CET-1",
        ("manifests",),
    )
    assert issue.project == "CET"  # from the key when Jira leaves the project out


async def test_jira_errors(world: World) -> None:
    jira, _ = await connected_jira(world)
    with pytest.raises(NotFound):
        await jira.issue("CET-1")
    with pytest.raises(InvalidValue):
        await jira.issue("not a key")


async def test_jira_needs_a_signed_in_connection(world: World) -> None:
    caller = FakeCaller()
    jira = JiraService(uow=world.uow, caller=caller, config=CONFIG)
    with pytest.raises(JiraNotConnected, match="connect Atlassian"):
        await jira.issue("CET-88")
    view = (await connect(world)()).server
    assert view is not None
    world.probe.outcome = ProbeOutcome(HealthStatus.NEEDS_SIGN_IN)
    await world.check(view.id)
    with pytest.raises(JiraNotConnected, match="sign in"):
        await jira.my_open_issues()
    assert caller.calls == []


async def test_my_open_issues(world: World) -> None:
    jira, caller = await connected_jira(world)
    (issue,) = await jira.my_open_issues()
    assert (issue.key, issue.project, issue.issue_type) == ("ATP-7823", "ATP", "Task")
    tool, args = caller.calls[-1]
    assert tool == "searchJiraIssuesUsingJql"
    assert (
        args["jql"] == "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC"
    )


async def test_connect_ignores_other_servers_on_the_same_host_but_another_port(
    world: World,
) -> None:
    local = AtlassianConfig("http://127.0.0.1:8001/mcp", "https://shippo.atlassian.net")
    other = await world.add(
        AddServer(name="other", transport="http", url="http://127.0.0.1:9000/mcp")
    )
    status = await ConnectAtlassianHandler(
        uow=world.uow, clock=world.clock, checks=world.checks, config=local
    )()
    assert status.server is not None
    assert status.server.id != other.id
