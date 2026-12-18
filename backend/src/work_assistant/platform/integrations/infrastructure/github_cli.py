"""The ``gh`` CLI's login (M2-D2): its token authenticates GitHub's MCP server and REST API.
The app never stores it; it asks ``gh`` again every few minutes."""

import asyncio
import os
import shutil
import time
from collections.abc import AsyncGenerator, Generator, Mapping

import httpx2

from work_assistant.platform.integrations.application.ports import GitHubCli, GitHubNotConnected

#: Where ``gh`` usually is; apps started from the Dock get a short PATH.
COMMON_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin", "/usr/bin")
TOKEN_TTL_S = 300.0
TIMEOUT_S = 15.0
HOST = "github.com"


class InstalledGhCli:
    """Implements ``GitHubCli``: ``WA_GH_CLI``, else ``gh`` on PATH or in the usual places."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._environ = os.environ if environ is None else environ
        self._token: tuple[str, float] | None = None
        self._lock = asyncio.Lock()

    def locate(self) -> str | None:
        explicit = self._environ.get("WA_GH_CLI")
        if explicit:
            return explicit if os.path.isfile(explicit) else None
        dirs = [
            *self._environ.get("PATH", "").split(os.pathsep),
            *(os.path.expanduser(d) for d in COMMON_DIRS),
        ]
        return shutil.which("gh", path=os.pathsep.join(d for d in dirs if d))

    async def token(self, *, fresh: bool = False) -> str:
        async with self._lock:
            if not fresh and self._token and self._token[1] > time.monotonic():
                return self._token[0]
            try:
                token = await self._read()
            except GitHubNotConnected:
                self._token = None  # a failed fresh read means the cached one is stale too
                raise
            self._token = (token, time.monotonic() + TOKEN_TTL_S)
            return token

    def forget(self) -> None:
        self._token = None

    async def _read(self) -> str:
        cli = self.locate()
        if cli is None:
            raise GitHubNotConnected(
                "the GitHub CLI (gh) isn't installed: run `brew install gh`, then `gh auth login`"
            )
        env = {k: v for k, v in self._environ.items() if k not in {"GH_TOKEN", "GITHUB_TOKEN"}}
        try:
            process = await asyncio.create_subprocess_exec(
                cli,
                "auth",
                "token",
                "--hostname",
                HOST,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            out, err = await asyncio.wait_for(process.communicate(), TIMEOUT_S)
        except (OSError, TimeoutError) as error:
            raise GitHubNotConnected(f"couldn't run gh: {error}") from None
        token = out.decode().strip()
        if process.returncode != 0 or not token:
            detail = err.decode().strip().splitlines()[-1:] or ["not logged in"]
            raise GitHubNotConnected(
                f"gh isn't logged in to GitHub ({detail[0]}): run `gh auth login`"
            )
        return token


class GhTokenAuth(httpx2.Auth):
    """Adds ``Authorization: Bearer <gh token>``; on a 401 asks ``gh`` again once (the
    token may have been refreshed or replaced since it was cached)."""

    requires_response_body = False

    def __init__(self, gh: GitHubCli) -> None:
        self._gh = gh

    def sync_auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        raise RuntimeError("GhTokenAuth is async only")

    async def async_auth_flow(
        self, request: httpx2.Request
    ) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        request.headers["Authorization"] = f"Bearer {await self._gh.token()}"
        response = yield request
        if response.status_code == 401:
            request.headers["Authorization"] = f"Bearer {await self._gh.token(fresh=True)}"
            yield request
