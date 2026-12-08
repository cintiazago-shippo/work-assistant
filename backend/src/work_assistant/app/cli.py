"""``work-assistant-server`` entry point, started by the Electron main process.

The session token is read from ``WA_SESSION_TOKEN``. ``--token`` exists for local
development only, because command-line arguments are visible in process lists.
"""

import argparse
import os
from collections.abc import Sequence

import uvicorn

from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="work-assistant-server")
    parser.add_argument("--port", type=int, default=None, help="port on 127.0.0.1")
    parser.add_argument("--token", default=None, help="dev only; prefer WA_SESSION_TOKEN")
    parser.add_argument("--reload", action="store_true", help="dev: reload on code changes")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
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
        )
    else:
        uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)


def _app_from_env() -> object:
    return create_app(Settings())
