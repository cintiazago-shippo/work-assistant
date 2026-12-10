"""M2-D14: only read scopes are asked for."""

import pytest

from work_assistant.platform.integrations.domain.scopes import read_only_scopes


@pytest.mark.parametrize(
    ("offered", "asked"),
    [
        (
            "observability:read alerts:modify dashboards:modify offline_access",
            "observability:read offline_access",
        ),
        (
            "read:jira-work write:jira-work read:me offline_access",
            "read:jira-work read:me offline_access",
        ),
        ("repo.read repo.write openid", "repo.read openid"),
        ("api_readonly admin", "api_readonly"),
        ("alerts:modify offline_access", None),  # nothing that reads: the server's default
        ("openid profile", None),
        ("", None),
        (None, None),
        ("observability:read observability:read", "observability:read"),
    ],
)
def test_m2_d14_read_only_scopes(offered: str | None, asked: str | None) -> None:
    assert read_only_scopes(offered) == asked


def test_words_that_only_contain_read_are_not_read_scopes() -> None:
    assert read_only_scopes("thread:write spreadsheet:edit") is None
