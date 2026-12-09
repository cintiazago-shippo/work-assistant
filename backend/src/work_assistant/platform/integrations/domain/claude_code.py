"""Reading MCP servers out of Claude Code's config (M2-D12). Pure: the files' JSON and the
environment come in, import candidates come out.

Claude Code keeps servers in ``~/.claude.json`` (``mcpServers`` for the user scope,
``projects[<path>].mcpServers`` for the local scope) and in a repository's ``.mcp.json``.
Each entry is ``{"type": "stdio", "command", "args", "env"}`` or
``{"type": "http" | "sse", "url", "headers", "oauth"}``; ``${VAR}`` and ``${VAR:-default}``
are expanded from the environment.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from work_assistant.platform.integrations.domain.connection import (
    CREDENTIAL_OUTSIDE_KEYCHAIN,
    NAME,
    SECRET_NAME,
    Source,
    SourceKind,
    Transport,
    looks_like_credential,
)

_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
_TRANSPORTS = {
    "stdio": Transport.STDIO,
    "http": Transport.HTTP,
    "streamable-http": Transport.HTTP,
    "streamable_http": Transport.HTTP,
    "sse": Transport.SSE,
}


@dataclass(frozen=True, slots=True)
class ImportCandidate:
    """One server found in Claude Code's config, with its secret values (never shown)."""

    source: Source
    #: The name to give it in the app (Claude Code's name, made a valid slug).
    name: str
    transport: Transport | None
    command: str | None = None
    args: tuple[str, ...] = ()
    url: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    oauth: bool = False
    oauth_client_id: str | None = None
    #: Why it can't be imported as is (missing variables, unsupported fields…).
    problems: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        """Stable id of the candidate in a preview: ``<kind>:<path>:<name>``."""
        return f"{self.source.kind.value}:{self.source.path or ''}:{self.source.name}"

    @property
    def importable(self) -> bool:
        return not self.problems


def slug(name: str) -> str:
    """Claude Code allows any server name; the app's names are lowercase slugs."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-_")[:40]
    return cleaned if NAME.match(cleaned) else "server"


def from_claude_json(
    data: Mapping[str, Any], environ: Mapping[str, str], *, project: str | None = None
) -> list[ImportCandidate]:
    """User-scope servers, plus the local-scope ones of every project (or just ``project``)."""
    found = _servers(data.get("mcpServers"), Source(SourceKind.CLAUDE_CODE_USER), environ)
    projects = data.get("projects")
    if isinstance(projects, Mapping):
        for path, settings in sorted(projects.items()):
            if project is not None and path != project:
                continue
            if isinstance(settings, Mapping):
                source = Source(SourceKind.CLAUDE_CODE_LOCAL, path=str(path))
                found += _servers(settings.get("mcpServers"), source, environ)
    return found


def from_mcp_json(
    data: Mapping[str, Any], environ: Mapping[str, str], *, repo: str
) -> list[ImportCandidate]:
    return _servers(data.get("mcpServers"), Source(SourceKind.MCP_JSON, path=repo), environ)


def _servers(raw: object, source: Source, environ: Mapping[str, str]) -> list[ImportCandidate]:
    if not isinstance(raw, Mapping):
        return []
    return [
        _candidate(str(name), entry, source, environ)
        for name, entry in sorted(raw.items())
        if isinstance(entry, Mapping)
    ]


def _candidate(
    name: str, entry: Mapping[str, Any], source: Source, environ: Mapping[str, str]
) -> ImportCandidate:
    problems: list[str] = []
    expand = _Expander(environ, problems)
    source = Source(source.kind, source.path, name)

    kind = str(entry.get("type") or entry.get("transport") or "").lower()
    url = entry.get("url") or entry.get("httpUrl")
    if not kind:
        kind = "http" if url else "stdio"
    transport = _TRANSPORTS.get(kind)
    if transport is None:
        problems.append(f"the {kind!r} transport is not supported")

    command = expand.text(entry.get("command")) if transport is Transport.STDIO else None
    args = tuple(expand.text(a) for a in _list(entry.get("args"))) if command else ()
    env = expand.mapping(entry.get("env"), "variable")
    headers = expand.mapping(entry.get("headers"), "header")
    if transport is Transport.STDIO and not command:
        problems.append("it has no command")
    if transport is not None and transport.remote:
        url = expand.text(url) if url else None
        if not url:
            problems.append("it has no URL")
        if env:  # Claude Code ignores env for remote servers; so do we.
            env = {}
    else:
        url = None
    if any(looks_like_credential(t) for t in (command or "", *args, url or "")):
        problems.append(CREDENTIAL_OUTSIDE_KEYCHAIN)
    if entry.get("headersHelper"):
        problems.append("its headers come from a script (headersHelper): add them by hand")

    oauth_settings = entry.get("oauth")
    client_id = None
    if isinstance(oauth_settings, Mapping):
        raw_id = oauth_settings.get("clientId") or oauth_settings.get("client_id")
        client_id = str(raw_id) if raw_id else None

    return ImportCandidate(
        source=source,
        name=slug(name),
        transport=transport,
        command=command,
        args=args,
        url=url,
        env=env,
        headers=headers,
        oauth=bool(oauth_settings) and transport is not None and transport.remote,
        oauth_client_id=client_id,
        problems=tuple(dict.fromkeys(problems)),
    )


def _list(raw: object) -> list[str]:
    return [str(a) for a in raw] if isinstance(raw, list) else []


class _Expander:
    def __init__(self, environ: Mapping[str, str], problems: list[str]) -> None:
        self._environ = environ
        self._problems = problems

    def text(self, raw: object) -> str:
        if raw is None:
            return ""

        def value(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            if name in self._environ:
                return self._environ[name]
            if default is not None:
                return default
            self._problems.append(f"it needs ${name}, which isn't set")
            return ""

        return _VAR.sub(value, str(raw))

    def mapping(self, raw: object, what: str) -> dict[str, str]:
        if not isinstance(raw, Mapping):
            return {}
        result: dict[str, str] = {}
        for key, val in raw.items():
            if not SECRET_NAME.match(str(key)):
                self._problems.append(f"{key!r} is not a valid {what} name")
                continue
            result[str(key)] = self.text(val)
        return result
