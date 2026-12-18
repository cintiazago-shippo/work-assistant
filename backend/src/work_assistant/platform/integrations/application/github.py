"""GitHub in Integrations (S2.6): the ``gh`` login (M2-D2) and GitHub's read-only MCP server
for runs (M2-D16)."""

from collections.abc import Callable
from dataclasses import dataclass

from work_assistant.platform.integrations.application.ports import (
    CheckQueue,
    GitHubCli,
    GitHubGateway,
    GitHubNotConnected,
    GitHubRateLimited,
    IntegrationsUnitOfWork,
)
from work_assistant.platform.integrations.application.use_cases import McpServerView
from work_assistant.platform.integrations.domain.connection import (
    ConnectionSpec,
    Endpoint,
    McpConnection,
    Source,
    TokenSource,
    Transport,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvariantViolation

GITHUB_SERVER = "github"


@dataclass(frozen=True, slots=True)
class GitHubStatusView:
    #: Where ``gh`` is, or None when it isn't installed.
    cli_path: str | None
    #: Who ``gh`` is logged in as (None when it isn't, or GitHub refused the token).
    login: str | None
    name: str | None
    #: Why it isn't connected, with what to run.
    error: str | None
    #: The ``github`` MCP server, once connected.
    server: McpServerView | None


@dataclass(frozen=True, slots=True)
class GitHubConfig:
    mcp_url: str


class _GitHubHandler:
    def __init__(
        self,
        *,
        uow: Callable[[], IntegrationsUnitOfWork],
        clock: Clock,
        checks: CheckQueue,
        gh: GitHubCli,
        gateway: GitHubGateway,
        config: GitHubConfig,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._checks = checks
        self._gh = gh
        self._gateway = gateway
        self._config = config

    async def _server(self) -> McpConnection | None:
        async with self._uow() as uow:
            connections = await uow.connections.all()
        return next((c for c in connections if c.spec.token_source is TokenSource.GH), None)


class GitHubStatusHandler(_GitHubHandler):
    async def __call__(self) -> GitHubStatusView:
        server = await self._server()
        view = McpServerView.of(server) if server else None
        cli = self._gh.locate()
        try:
            # A fresh token first: the cached login would hide a `gh auth logout` (S5.1).
            await self._gh.token(fresh=True)
            user = await self._gateway.whoami()
        except (GitHubNotConnected, GitHubRateLimited) as error:
            return GitHubStatusView(cli, None, None, str(error), view)
        return GitHubStatusView(cli, user.login, user.name, None, view)


class ConnectGitHubHandler(_GitHubHandler):
    """Add (or turn back on) the ``github`` MCP server that uses the ``gh`` token."""

    async def __call__(self) -> GitHubStatusView:
        await self._gh.token()  # GitHubNotConnected says what to run
        now = self._clock.now()
        async with self._uow() as uow:
            existing = next(
                (c for c in await uow.connections.all() if c.spec.token_source is TokenSource.GH),
                None,
            )
            if existing is None:
                if await uow.connections.by_name(GITHUB_SERVER) is not None:
                    raise InvariantViolation(
                        f"a server called {GITHUB_SERVER!r} already exists (imported or added "
                        "by hand): remove or rename it to connect GitHub through gh"
                    )
                existing = McpConnection.add(
                    ConnectionSpec(
                        name=GITHUB_SERVER,
                        endpoint=Endpoint(Transport.HTTP, url=self._config.mcp_url),
                        token_source=TokenSource.GH,
                    ),
                    source=Source(),
                    at=now,
                )
                await uow.connections.add(existing)
            else:
                existing.set_enabled(True, at=now)
                await uow.connections.save(existing)
            await uow.commit()
        await self._checks.check_later(existing.id)
        return await GitHubStatusHandler(
            uow=self._uow,
            clock=self._clock,
            checks=self._checks,
            gh=self._gh,
            gateway=self._gateway,
            config=self._config,
        )()
