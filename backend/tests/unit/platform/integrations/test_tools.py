"""M2-D17: which tools read."""

import pytest

from work_assistant.platform.integrations.domain.tools import is_read_tool, words


@pytest.mark.parametrize(
    "name",
    [
        "getJiraIssue",
        "searchJiraIssuesUsingJql",
        "getAccessibleAtlassianResources",
        "atlassianUserInfo",
        "executeRead",
        "discover",
        "list_pull_requests",
        "query_logs",
        "fetch",
        "lookupJiraAccountId",
    ],
)
def test_m2_d17_tools_that_read(name: str) -> None:
    assert is_read_tool(name)


@pytest.mark.parametrize(
    "name",
    [
        "createJiraIssue",
        "editJiraIssue",
        "transitionJiraIssue",
        "addCommentToJiraIssue",
        "addOrEditJiraIssueComment",
        "updateConfluencePage",
        "executeWrite",
        "executeDestructive",
        "addTeamworkGraphContext",
        "delete_repo",
        "run_nrql_query",
        "",
    ],
)
def test_m2_d17_tools_that_write_or_are_unknown(name: str) -> None:
    assert not is_read_tool(name)


def test_the_servers_read_only_hint_wins() -> None:
    assert is_read_tool("run_nrql_query", read_only_hint=True)


def test_words() -> None:
    assert words("executeRead") == ["execute", "read"]
    assert words("get_issue") == ["get", "issue"]
    assert words("getJQLResults") == ["get", "jql", "results"]
