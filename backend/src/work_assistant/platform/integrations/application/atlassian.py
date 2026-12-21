"""Atlassian in Integrations (S2.7): the `atlassian` MCP server — OAuth sign-in (M2-D11),
read-only for runs (M2-D17) — and the Jira gateway on top of it."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from work_assistant.platform.integrations.application.ports import (
    CheckQueue,
    ConfluencePage,
    IntegrationsUnitOfWork,
    JiraComment,
    JiraFields,
    JiraIssue,
    JiraNotConnected,
    McpToolCaller,
    McpToolError,
    OAuthTarget,
)
from work_assistant.platform.integrations.application.use_cases import McpServerView
from work_assistant.platform.integrations.domain.connection import (
    ConnectionSpec,
    Endpoint,
    HealthStatus,
    McpConnection,
    OAuthSettings,
    Source,
    Transport,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound

ATLASSIAN_SERVER = "atlassian"
ATLASSIAN_HOST = "mcp.atlassian.com"
ISSUE_KEY = re.compile(r"^[A-Z][A-Z0-9_]{0,19}-[0-9]{1,9}$")
MY_OPEN_ISSUES = "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC"
MAX_OPEN_ISSUES = 50
#: Where custom fields are looked for by name (any recent issue of mine shows them all).
FIELDS_PROBE = "assignee = currentUser() OR reporter = currentUser() ORDER BY updated DESC"
COPILOT_NAMES = ("copilot", "co-pilot")
POINTS_NAMES = ("story points", "story point estimate")
EPIC_LINK_NAMES = ("epic link",)
SEARCH_PAGE = 100


@dataclass(frozen=True, slots=True)
class AtlassianConfig:
    mcp_url: str
    #: e.g. ``https://shippo.atlassian.net`` (setting ``jira_base_url``)
    site_url: str | None

    @property
    def site(self) -> str | None:
        """The host tools take as ``cloudId``: ``shippo.atlassian.net``."""
        return urlsplit(self.site_url).hostname if self.site_url else None


@dataclass(frozen=True, slots=True)
class AtlassianStatusView:
    site_url: str | None
    server: McpServerView | None


def _is_atlassian(connection: McpConnection) -> bool:
    url = connection.spec.endpoint.url
    return bool(url) and urlsplit(url).hostname == ATLASSIAN_HOST


async def _find(uow: IntegrationsUnitOfWork, mcp_url: str) -> McpConnection | None:
    """The connection for Atlassian: one at ``mcp.atlassian.com``, or at the configured
    MCP URL's host and port."""
    where = urlsplit(mcp_url).netloc
    for connection in await uow.connections.all():
        url = connection.spec.endpoint.url
        if _is_atlassian(connection) or (url and urlsplit(url).netloc == where):
            return connection
    return None


class _AtlassianHandler:
    def __init__(
        self,
        *,
        uow: Callable[[], IntegrationsUnitOfWork],
        clock: Clock,
        checks: CheckQueue,
        config: AtlassianConfig,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._checks = checks
        self._config = config

    async def _status(self) -> AtlassianStatusView:
        async with self._uow() as uow:
            server = await _find(uow, self._config.mcp_url)
        return AtlassianStatusView(
            self._config.site_url, McpServerView.of(server) if server else None
        )


class AtlassianStatusHandler(_AtlassianHandler):
    async def __call__(self) -> AtlassianStatusView:
        return await self._status()


class ConnectAtlassianHandler(_AtlassianHandler):
    """Add the read-only `atlassian` server — or adopt one already pointing at Atlassian's
    MCP (e.g. imported from Claude Code): it moves to the v2 URL, signs in with OAuth and
    becomes read-only. Signing in is the next step (S2.5)."""

    async def __call__(self) -> AtlassianStatusView:
        now = self._clock.now()
        async with self._uow() as uow:
            connection = await _find(uow, self._config.mcp_url)
            if connection is None:
                if await uow.connections.by_name(ATLASSIAN_SERVER) is not None:
                    raise InvariantViolation(
                        f"a server called {ATLASSIAN_SERVER!r} already exists and isn't "
                        "Atlassian's: remove or rename it to connect Atlassian"
                    )
                connection = McpConnection.add(self._spec(None), source=Source(), at=now)
                await uow.connections.add(connection)
            else:
                spec = self._spec(connection.spec)
                if spec != connection.spec:
                    connection.change(spec, at=now)
                connection.set_enabled(True, at=now)
                await uow.connections.save(connection)
            await uow.commit()
        await self._checks.check_later(connection.id)
        return await self._status()

    def _spec(self, old: ConnectionSpec | None) -> ConnectionSpec:
        endpoint = Endpoint(Transport.HTTP, url=self._config.mcp_url)
        if old is None:
            return ConnectionSpec(
                name=ATLASSIAN_SERVER, endpoint=endpoint, oauth=OAuthSettings(True), read_only=True
            )
        return replace(
            old,
            endpoint=endpoint,
            env_names=(),
            oauth=replace(old.oauth, enabled=True),
            token_source=None,
            read_only=True,
        )


# ----------------------------------------------------------------------------- Jira


class JiraService:
    """Implements ``JiraGateway`` with the `atlassian` server's read tools."""

    def __init__(
        self,
        *,
        uow: Callable[[], IntegrationsUnitOfWork],
        caller: McpToolCaller,
        config: AtlassianConfig,
    ) -> None:
        self._uow = uow
        self._caller = caller
        self._config = config

    async def issue(self, key: str) -> JiraIssue:
        key = key.strip().upper()
        if not ISSUE_KEY.match(key):
            raise InvalidValue(f"{key!r} is not a Jira issue key (like CET-88)")
        try:
            # "evidence" adds the type and parent; the description comes back as markdown.
            result = await self._call(
                "getJiraIssue",
                {"issueIdOrKey": key, "view": "evidence", "responseContentFormat": "markdown"},
            )
        except McpToolError as error:
            if _looks_missing(str(error)):
                raise NotFound(f"Jira has no issue {key} (or you can't see it)") from None
            raise InvariantViolation(f"Jira couldn't read {key}: {error}") from None
        data = _data(result)
        if not isinstance(data, Mapping) or "key" not in data:
            raise NotFound(f"Jira has no issue {key}")
        return self._issue(data)

    async def comments(self, key: str, *, limit: int = 20) -> list[JiraComment]:
        key = key.strip().upper()
        if not ISSUE_KEY.match(key):
            raise InvalidValue(f"{key!r} is not a Jira issue key (like CET-88)")
        try:
            result = await self._call(
                "listJiraIssueComments",
                {
                    "issueIdOrKey": key,
                    "maxResults": limit,
                    "orderBy": "-created",
                    "responseContentFormat": "markdown",
                },
            )
        except McpToolError as error:
            if _looks_missing(str(error)):
                raise NotFound(f"Jira has no issue {key} (or you can't see it)") from None
            raise InvariantViolation(f"Jira couldn't read {key}'s comments: {error}") from None
        data = _data(result)
        rows = data.get("comments", []) if isinstance(data, Mapping) else data
        found: list[JiraComment] = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, Mapping):
                continue
            author = row.get("author") or {}
            found.append(
                JiraComment(
                    author=str(author.get("displayName") or "Someone")
                    if isinstance(author, Mapping)
                    else "Someone",
                    body_md=_text(row.get("body")) or "",
                    created_at=_time(row.get("created")),
                )
            )
        found.sort(key=lambda c: c.created_at.timestamp() if c.created_at else 0, reverse=True)
        return found[:limit]

    async def page(self, url: str) -> ConfluencePage:
        """``ConfluenceGateway``: a page (or live doc, blog) as markdown, read-only."""
        url = url.strip()
        if not url.startswith("https://") or "/wiki/" not in url:
            raise InvalidValue(f"{url} is not a Confluence page URL")
        try:
            result = await self._call(
                "getConfluenceContent",
                {"contentUrl": url, "content_format": "markdown", "detail": "full"},
            )
        except McpToolError as error:
            if _looks_missing(str(error)):
                raise NotFound("Confluence has no such page (or you can't see it)") from None
            raise InvariantViolation(f"Confluence couldn't read the page: {error}") from None
        data = _data(result)
        if not isinstance(data, Mapping):
            raise NotFound("Confluence returned no page")
        body = data.get("body")
        text = body.get("value") if isinstance(body, Mapping) else body
        if not isinstance(text, str):
            text = data.get("content") if isinstance(data.get("content"), str) else ""
        title = str(data.get("title") or (data.get("metadata") or {}).get("title") or "Untitled")
        return ConfluencePage(title=title, url=url, markdown=str(text).strip())

    async def my_open_issues(self) -> list[JiraIssue]:
        try:
            result = await self._call(
                "searchJiraIssuesUsingJql",
                {"jql": MY_OPEN_ISSUES, "maxResults": MAX_OPEN_ISSUES, "view": "compact"},
            )
        except McpToolError as error:
            raise InvariantViolation(f"Jira search failed: {error}") from None
        data = _data(result)
        issues = data.get("issues", []) if isinstance(data, Mapping) else []
        return [self._issue(i) for i in issues if isinstance(i, Mapping) and "key" in i]

    async def fields(self) -> JiraFields:
        data = await self._search_page(FIELDS_PROBE, 5, None)
        copilot = points = None
        for issue in data.get("issues", []) if isinstance(data, Mapping) else []:
            custom = (
                ((issue.get("fields") or {}).get("customFields") or {})
                if isinstance(issue, Mapping)
                else {}
            )
            for name, value in custom.items():
                field_id = value.get("id") if isinstance(value, Mapping) else None
                if not isinstance(field_id, str):
                    continue
                if name.strip().lower() in COPILOT_NAMES:
                    copilot = copilot or field_id
                if name.strip().lower() in POINTS_NAMES:
                    points = points or field_id
        return JiraFields(copilot=copilot, points=points)

    async def search(self, jql: str, *, limit: int = 1000) -> list[JiraIssue]:
        found: list[JiraIssue] = []
        token: str | None = None
        while len(found) < limit:
            data = await self._search_page(jql, min(SEARCH_PAGE, limit - len(found)), token)
            issues = data.get("issues", []) if isinstance(data, Mapping) else []
            found += [self._issue(i) for i in issues if isinstance(i, Mapping) and "key" in i]
            token = data.get("nextPageToken") if isinstance(data, Mapping) else None
            if not issues or not token or (isinstance(data, Mapping) and data.get("isLast")):
                break
        return found

    async def _search_page(self, jql: str, size: int, token: str | None) -> Any:
        arguments: dict[str, object] = {"jql": jql, "maxResults": size, "view": "evidence"}
        if token:
            arguments["nextPageToken"] = token
        try:
            return _data(await self._call("searchJiraIssuesUsingJql", arguments))
        except McpToolError as error:
            raise InvariantViolation(f"Jira search failed: {error}") from None

    async def me(self) -> str | None:
        """My Atlassian display name (``atlassianUserInfo``, read-only; S3.5.5), or None."""
        try:
            result = await self._call("atlassianUserInfo", {}, site=False)
        except McpToolError:
            return None
        data = _data(result)
        name = data.get("name") if isinstance(data, Mapping) else None
        return (name.strip() or None) if isinstance(name, str) else None

    async def _call(self, tool: str, arguments: dict[str, object], *, site: bool = True) -> object:
        if not self._config.site:
            raise JiraNotConnected("set the Jira site (jira_base_url) first")
        async with self._uow() as uow:
            connection = await _find(uow, self._config.mcp_url)
        if connection is None or not connection.enabled:
            raise JiraNotConnected("connect Atlassian in Settings → Integrations")
        if connection.health.status is HealthStatus.NEEDS_SIGN_IN:
            raise JiraNotConnected("sign in to Atlassian in Settings → Integrations")
        target = OAuthTarget(
            connection.id, connection.spec.endpoint.url or "", connection.spec.oauth.client_id
        )
        return await self._caller.call(
            target, tool, {"cloudId": self._config.site, **arguments} if site else arguments
        )

    def _issue(self, data: Mapping[str, Any]) -> JiraIssue:
        fields = data.get("fields") or {}
        status = fields.get("status") or {}
        key = str(data["key"])
        site = (self._config.site_url or "").rstrip("/")
        return JiraIssue(
            key=key,
            summary=str(fields.get("summary") or ""),
            status=str(status.get("name") or ""),
            status_category=str((status.get("statusCategory") or {}).get("name") or ""),
            issue_type=_name(fields.get("issuetype")),
            priority=_name(fields.get("priority")),
            assignee=(fields.get("assignee") or {}).get("displayName"),
            project=(fields.get("project") or {}).get("key") or key.split("-", 1)[0],
            labels=tuple(str(label) for label in fields.get("labels") or []),
            url=f"{site}/browse/{key}",
            updated_at=_time(fields.get("updated")),
            description_md=_text(fields.get("description")),
            components=tuple(
                n for c in fields.get("components") or [] if (n := _name(c)) is not None
            ),
            parent_key=(fields.get("parent") or {}).get("key"),
            parent_summary=((fields.get("parent") or {}).get("fields") or {}).get("summary"),
            resolved_at=_time(fields.get("resolutiondate")),
            **_custom(fields.get("customFields")),
        )


def _custom(custom: object) -> dict[str, Any]:
    """Points, Epic Link and Copilot from the ``evidence`` view's custom fields (by name)."""
    found: dict[str, Any] = {}
    if not isinstance(custom, Mapping):
        return found
    for name, entry in custom.items():
        value = entry.get("value") if isinstance(entry, Mapping) else None
        key = str(name).strip().lower()
        if key in POINTS_NAMES and isinstance(value, int | float) and not isinstance(value, bool):
            found["points"] = float(value)
        elif key in EPIC_LINK_NAMES and isinstance(value, str) and ISSUE_KEY.match(value):
            found["epic_link"] = value
        elif key in COPILOT_NAMES and isinstance(value, list):
            found["copilots"] = tuple(
                str(v["displayName"])
                for v in value
                if isinstance(v, Mapping) and v.get("displayName")
            )
    return found


def _data(result: object) -> Any:
    return result.get("data", result) if isinstance(result, Mapping) else result


def _text(value: object) -> str | None:
    """Markdown (or HTML when it can't be markdown); anything else (ADF) is dropped."""
    return value.strip() or None if isinstance(value, str) else None


def _name(value: object) -> str | None:
    return str(value["name"]) if isinstance(value, Mapping) and value.get("name") else None


def _time(raw: object) -> datetime | None:
    """Jira's ``2026-12-11T08:10-0800`` (and ISO variants)."""
    if not isinstance(raw, str) or not raw:
        return None
    for pattern in ("%Y-%m-%dT%H:%M%z", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(raw, pattern)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _looks_missing(text: str) -> bool:
    lowered = text.lower()
    return any(p in lowered for p in ("not found", "does not exist", "404", "no issue"))
