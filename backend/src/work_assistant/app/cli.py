"""``work-assistant-server`` entry point, started by the Electron main process.

``work-assistant-server mcp`` instead runs the app MCP server's stdio bridge (M2-D18).

The session token is read from ``WA_SESSION_TOKEN``. ``--token`` exists for local
development only, because command-line arguments are visible in process lists.
"""

import argparse
import asyncio
import contextlib
import os
import sys
from collections.abc import Callable, Sequence
from types import FrameType

import uvicorn

from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.platform.mcp_server.infrastructure.keychain import read_token
from work_assistant.platform.mcp_server.infrastructure.stdio_bridge import StdioBridge, run_bridge

SHUTDOWN_GRACE_SECONDS = 5


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="work-assistant-server")
    parser.add_argument("--port", type=int, default=None, help="port on 127.0.0.1")
    parser.add_argument("--token", default=None, help="dev only; prefer WA_SESSION_TOKEN")
    parser.add_argument("--reload", action="store_true", help="dev: reload on code changes")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["mcp"]:
        run_mcp_bridge()
        return
    args = parse_args(argv)
    if args.port is not None:
        os.environ["WA_PORT"] = str(args.port)
    if args.token is not None:
        os.environ["WA_SESSION_TOKEN"] = args.token
    settings = Settings()  # values come from the environment

    if args.reload:
        uvicorn.run(
            "work_assistant.app.cli:_app_from_env",
            factory=True,
            host=settings.host,
            port=settings.port,
            reload=True,
            log_config=None,
            timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS,
        )
    else:
        app = create_app(settings)
        config = uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            log_config=None,
            timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS,
        )
        stream = app.state.application.core.event_stream()
        server = _Server(config, on_exit=stream.close if stream is not None else None)
        # uvicorn re-raises the stop signal after a clean shutdown (like uvicorn.run does).
        with contextlib.suppress(KeyboardInterrupt):
            server.run()


def run_mcp_bridge() -> None:
    """``work-assistant-server mcp``: the app MCP server over stdio (M2-D18). Reads only
    ``WA_PORT``; it never needs the session token or the database."""
    port = int(os.environ.get("WA_PORT") or Settings.model_fields["port"].default)
    bridge = StdioBridge(f"http://127.0.0.1:{port}/api/v1/mcp_server/mcp", read_token)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_bridge(bridge))


def _app_from_env() -> object:
    return create_app(Settings())


class _Server(uvicorn.Server):
    """Ends open event streams as soon as shutdown starts.

    uvicorn waits for open connections before running the app's shutdown, and an event
    stream never ends by itself, so without this every quit would wait the full grace
    period and then cancel the streams with an error.
    """

    def __init__(self, config: uvicorn.Config, on_exit: Callable[[], None] | None) -> None:
        super().__init__(config)
        self._on_exit = on_exit

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        if self._on_exit is not None:
            asyncio.get_running_loop().call_soon_threadsafe(self._on_exit)
        super().handle_exit(sig, frame)
