"""Reads Claude Code's MCP config from disk (M2-D12): ``~/.claude.json`` (or
``$CLAUDE_CONFIG_DIR/.claude.json``) and a repository's ``.mcp.json``."""

import asyncio
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from work_assistant.platform.integrations.domain.claude_code import (
    ImportCandidate,
    from_claude_json,
    from_mcp_json,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_BYTES = 20 * 1024 * 1024  # ~/.claude.json grows with history; stay generous


class ClaudeCodeFiles:
    """Implements ``ClaudeCodeConfig``."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._environ = os.environ if environ is None else environ

    def claude_json_path(self) -> Path:
        config_dir = self._environ.get("CLAUDE_CONFIG_DIR")
        if config_dir:
            return Path(config_dir).expanduser() / ".claude.json"
        home = self._environ.get("HOME") or str(Path.home())
        return Path(home) / ".claude.json"

    async def candidates(self, repo: str | None = None) -> list[ImportCandidate]:
        return await asyncio.to_thread(self._read, repo)

    def _read(self, repo: str | None) -> list[ImportCandidate]:
        environ = dict(self._environ)
        found: list[ImportCandidate] = []
        claude_json = self.claude_json_path()
        if claude_json.is_file():
            found += from_claude_json(_load(claude_json), environ)
        if repo:
            folder = Path(repo).expanduser()
            if not folder.is_absolute() or not folder.is_dir():
                raise InvalidValue(f"{repo} is not a folder")
            mcp_json = folder / ".mcp.json"
            if not mcp_json.is_file():
                raise InvalidValue(f"there is no .mcp.json in {folder}")
            found += from_mcp_json(_load(mcp_json), environ, repo=str(folder))
        return found


def _load(path: Path) -> Mapping[str, Any]:
    try:
        if path.stat().st_size > MAX_BYTES:
            raise InvalidValue(f"{path} is too big to read")
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InvalidValue(f"couldn't read {path}: {error}") from None
    if not isinstance(data, Mapping):
        raise InvalidValue(f"{path} is not a JSON object")
    return data
