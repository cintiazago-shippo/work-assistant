"""GitHub status and connect (S2.6, M2-D2, M2-D16)."""

import pytest

from tests.unit.platform.integrations.test_use_cases import World
from work_assistant.platform.integrations.application.github import (
    ConnectGitHubHandler,
    GitHubConfig,
    GitHubStatusHandler,
)
from work_assistant.platform.integrations.application.ports import (
    Check,
    GitHubNotConnected,
    GitHubUser,
    PullRequest,
    PullRequestSummary,
)
from work_assistant.platform.integrations.application.use_cases import AddServer
from work_assistant.shared_kernel.domain.errors import InvariantViolation

MCP_URL = "https://api.githubcopilot.com/mcp/readonly"


class FakeGh:
    def __init__(self, logged_in: bool = True) -> None:
        self.logged_in = logged_in

    def locate(self) -> str | None:
        return "/opt/homebrew/bin/gh"

    async def token(self, *, fresh: bool = False) -> str:
        if not self.logged_in:
            raise GitHubNotConnected("gh isn't logged in to GitHub: run `gh auth login`")
        return "gho_x"


class FakeGateway:
    def __init__(self, gh: FakeGh) -> None:
        self._gh = gh

    async def whoami(self) -> GitHubUser:
        await self._gh.token()
        return GitHubUser("cintiazago-shippo", "Cintia")

    async def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        raise NotImplementedError

    async def review_requests(self) -> list[PullRequestSummary]:
        return []

    async def checks(self, owner: str, repo: str, number: int) -> list[Check]:
        return []


@pytest.fixture
def world() -> World:
    return World()


def handlers(world: World, gh: FakeGh) -> tuple[GitHubStatusHandler, ConnectGitHubHandler]:
    deps = {
        "uow": world.uow,
        "clock": world.clock,
        "checks": world.checks,
        "gh": gh,
        "gateway": FakeGateway(gh),
        "config": GitHubConfig(MCP_URL),
    }
    return GitHubStatusHandler(**deps), ConnectGitHubHandler(**deps)  # type: ignore[arg-type]


async def test_status_before_connecting(world: World) -> None:
    status, _ = handlers(world, FakeGh())
    view = await status()
    assert (view.cli_path, view.login, view.error, view.server) == (
        "/opt/homebrew/bin/gh",
        "cintiazago-shippo",
        None,
        None,
    )


async def test_m2_d16_connect_adds_the_read_only_github_server(world: World) -> None:
    _, connect = handlers(world, FakeGh())
    view = await connect()
    assert view.server is not None
    assert (view.server.name, view.server.url, view.server.token_source) == (
        "github",
        MCP_URL,
        "gh",
    )
    assert view.server.header_names == []
    assert len(world.checks.queued) == 1

    again = await connect()  # turns it back on, doesn't add another
    assert again.server is not None
    assert again.server.id == view.server.id
    assert len(await world.list()) == 1


async def test_connect_needs_gh_logged_in(world: World) -> None:
    status, connect = handlers(world, FakeGh(logged_in=False))
    with pytest.raises(GitHubNotConnected, match="gh auth login"):
        await connect()
    view = await status()
    assert view.login is None
    assert view.error is not None


async def test_connect_does_not_take_over_another_github_server(world: World) -> None:
    await world.add(AddServer(name="github", transport="http", url=MCP_URL))
    _, connect = handlers(world, FakeGh())
    with pytest.raises(InvariantViolation, match="already exists"):
        await connect()


async def test_resolving_the_gh_server_goes_through_the_proxy(world: World) -> None:
    _, connect = handlers(world, FakeGh())
    view = await connect()
    assert view.server is not None
    await world.check(view.server.id)
    resolved = await world.servers.resolve(["github"], "run-1")
    (server,) = resolved.servers
    assert server.headers == {}
    upstream = world.proxy.open_runs["run-1"]["github"]
    assert (upstream.url, upstream.token_source, upstream.oauth) == (MCP_URL, "gh", False)
