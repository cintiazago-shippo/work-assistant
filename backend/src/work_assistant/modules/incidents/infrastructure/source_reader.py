"""``SourceReader`` over the integrations facades (S6.2): Jira (``JIRA``), GitHub search
(``GITHUB``) and New Relic through the read-only MCP reader (``MCP_READER``). Only tools that
read are called (INC-NFR-02); the NRQL is the app's own.

New Relic's answers are read defensively: lists of records are found wherever they sit in
the JSON, fields by their usual names, and a plain-text answer is kept as the signal's text.
"""

import asyncio
import base64
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from work_assistant.modules.incidents.application.ports import SourceRead, SourceUnavailable
from work_assistant.modules.incidents.domain.signals import (
    Draft,
    error_rate_nrql,
    jira_severity,
    new_relic_severity,
)
from work_assistant.modules.incidents.domain.sources import SourceRef
from work_assistant.platform.integrations.api import (
    GITHUB,
    JIRA,
    MCP_READER,
    GitHubNotConnected,
    GitHubRateLimited,
    JiraNotConnected,
    McpSourceUnavailable,
    McpToolError,
    McpToolRefused,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

GUID = ("guid", "entity_guid", "entityGuid", "entity_guids", "guids")
ACCOUNT = ("account_id", "accountId", "account")
QUERY = ("query", "nrql", "nrql_query")
ISSUE = ("issue_id", "issueId", "id", "incident_id", "incidentId")
LATER = "connected — reading it arrives in S6.2b"


class FacadeSourceReader:
    """Implements ``SourceReader``."""

    def __init__(self, facades: FacadeRegistry, orgs: str | Sequence[str]) -> None:
        self._facades = facades
        names = orgs.split(",") if isinstance(orgs, str) else orgs
        self._orgs = [o.strip() for o in names if o.strip()]

    async def read(self, source: SourceRef) -> SourceRead:
        if source.system == "jira":
            return await self._jira(source, signals=True)
        if source.system == "newrelic":
            return await self._new_relic(source, signals=True)
        return await self._later(source)

    async def preview(self, source: SourceRef) -> SourceRead:
        if source.system == "jira":
            return await self._jira(source, signals=False)
        if source.system == "newrelic":
            return await self._new_relic(source, signals=False)
        return await self._later(source)

    async def _later(self, source: SourceRef) -> SourceRead:
        """incident.io and Slack: connected from Settings now, read from S6.2b."""
        connected = await self._facades.get(MCP_READER).connected(source.system)
        if connected:
            raise SourceUnavailable(LATER, not_connected=True)
        label = "incident.io" if source.system == "incidentio" else "Slack"
        raise SourceUnavailable(
            f"{label} isn't connected — connect it in Settings → Integrations",
            not_connected=True,
        )

    # --- Jira ---------------------------------------------------------------------------

    async def _jira(self, source: SourceRef, *, signals: bool) -> SourceRead:
        jira = self._facades.get(JIRA)
        try:
            issue = await jira.issue(source.key)
            if not signals:
                return SourceRead([], issue.summary, jira_severity(issue.priority))
            comments, prs = await asyncio.gather(
                jira.comments(source.key, limit=20), self._prs(source.key)
            )
        except JiraNotConnected as error:
            raise SourceUnavailable(str(error), not_connected="connect" in str(error)) from None
        except (NotFound, InvariantViolation) as error:
            raise SourceUnavailable(str(error)) from None
        facts = " · ".join(
            x
            for x in (
                issue.issue_type,
                issue.status,
                issue.priority and f"{issue.priority} priority",
            )
            if x
        )
        drafts = [
            Draft(
                kind="ticket",
                title=f"{issue.key} · {issue.summary}",
                body_md=f"{facts}\n\n{issue.description_md or ''}".strip(),
                url=issue.url,
                at=issue.updated_at,
            )
        ]
        if comments:
            body = "\n\n".join(
                f"{c.author} · {c.created_at:%b %d %H:%M} UTC\n{c.body_md}"
                if c.created_at
                else f"{c.author}\n{c.body_md}"
                for c in comments
            )
            drafts.append(
                Draft(
                    kind="comments",
                    title=f"{len(comments)} {_plural(len(comments), 'comment')} on {issue.key}",
                    body_md=body,
                    url=issue.url,
                    at=comments[0].created_at,
                )
            )
        if prs is not None:
            drafts.append(prs)
        return SourceRead(drafts, issue.summary, jira_severity(issue.priority))

    async def _prs(self, key: str) -> Draft | None:
        """PRs in my orgs that mention the key (GitHub search, read-only)."""
        github = self._facades.get(GITHUB)
        orgs = " ".join(f"org:{o}" for o in self._orgs)
        try:
            found = await github.search_pull_requests(f'is:pr "{key}" {orgs}'.strip(), limit=20)
        except (GitHubNotConnected, GitHubRateLimited, InvariantViolation):
            return None  # the ticket and its comments are still worth having
        if not found:
            return None
        lines = [
            f"- {p.owner}/{p.repo}#{p.number} {p.title} · {p.author} · "
            f"{'merged' if p.merged_at else p.state or 'open'}"
            for p in found
        ]
        return Draft(
            kind="pull_requests",
            title=f"{len(found)} PR{'s' if len(found) != 1 else ''} mention {key}",
            body_md="\n".join(lines),
            data={
                "pulls": [
                    {
                        "repo": f"{p.owner}/{p.repo}",
                        "number": p.number,
                        "url": p.url,
                        "title": p.title,
                        "merged": p.merged_at is not None,
                    }
                    for p in found
                ]
            },
            at=max(p.updated_at for p in found),
        )

    # --- New Relic ----------------------------------------------------------------------

    async def _nr(
        self, tool: str, args: Mapping[str, object], aliases: Mapping[str, Sequence[str]]
    ) -> object:
        try:
            return await self._facades.get(MCP_READER).read("newrelic", tool, args, aliases=aliases)
        except McpSourceUnavailable as error:
            raise SourceUnavailable(str(error), not_connected=error.not_connected) from None

    async def _new_relic(self, source: SourceRef, *, signals: bool) -> SourceRead:
        drafts: list[Draft] = []
        title: str | None = None
        severity: str | None = None
        guid = source.key
        if source.detail in ("issue", "alert"):
            try:
                answer = await self._nr(
                    "search_incident", {"issue_id": source.key}, {"issue_id": ISSUE}
                )
            except (McpToolError, McpToolRefused) as error:
                raise SourceUnavailable(f"New Relic couldn't find it: {error}") from None
            issue = next(_records(answer), None) or {}
            title = _first(issue, "title", "name", "conditionName", "issueTitle")
            severity = new_relic_severity(_first(issue, "priority", "severity"))
            guids = _first_list(issue, "entityGuids", "entity_guids", "entities", "entityGuid")
            drafts.append(
                Draft(
                    kind="issue",
                    title=title or f"New Relic {source.detail} {source.key}",
                    body_md=_text(answer) if not issue else _facts(issue),
                    url=source.url,
                    at=_time(_first(issue, "createdAt", "activatedAt", "openedAt", "timestamp")),
                )
            )
            if not guids:
                return SourceRead(drafts if signals else [], title, severity)
            guid = guids[0]
        if not signals and title:
            return SourceRead([], title, severity)
        account, kind = _from_guid(guid)
        try:
            entity_answer = await self._nr("get_entity", {"guid": guid}, {"guid": GUID})
        except (McpToolError, McpToolRefused) as error:
            raise SourceUnavailable(f"New Relic couldn't read the entity: {error}") from None
        entity = next(_records(entity_answer), None) or {}
        name = _first(entity, "name", "entityName") or source.label
        kind = _first(entity, "entityType", "type", "domain") or kind
        account = _first(entity, "accountId", "account_id") or account
        if not signals:
            return SourceRead([], title or name, severity)
        drafts.append(
            Draft(
                kind="entity",
                title=f"{name}",
                body_md=_facts(entity) or _text(entity_answer),
                url=source.url,
            )
        )
        results = await asyncio.gather(
            self._error_rate(guid, kind, account),
            self._errors(guid),
            self._deployments(guid),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, SourceUnavailable):
                raise result
            if isinstance(result, Draft):
                drafts.append(result)
        return SourceRead(drafts, title or name, severity)

    async def _error_rate(self, guid: str, kind: str | None, account: str | None) -> Draft | None:
        nrql = error_rate_nrql(kind, guid)
        args: dict[str, object] = {"query": nrql}
        if account:
            args["account_id"] = int(account) if str(account).isdigit() else account
        try:
            answer = await self._nr(
                "execute_nrql_query", args, {"query": QUERY, "account_id": ACCOUNT}
            )
        except (McpToolError, McpToolRefused):
            return None
        points = []
        for row in _records(answer):
            start = row.get("beginTimeSeconds") or row.get("timestamp")
            value = next(
                (
                    v
                    for k, v in row.items()
                    if k not in ("beginTimeSeconds", "endTimeSeconds", "timestamp")
                    and isinstance(v, int | float)
                ),
                None,
            )
            if isinstance(start, int | float) and value is not None:
                points.append([int(start), float(value)])
        label = "Error rate" if "percentage" in nrql else "Errors"
        if not points:
            return Draft(
                kind="error_rate",
                title=f"{label}, last 24 h",
                body_md=_text(answer),
                data={"nrql": nrql},
            )
        values = [p[1] for p in points]
        unit = "%" if label == "Error rate" else ""
        return Draft(
            kind="error_rate",
            title=f"{label}, last 24 h",
            body_md=f"{min(values):.2f}{unit} → {max(values):.2f}{unit} (min → max)",
            data={"nrql": nrql, "points": points, "unit": unit},
        )

    async def _errors(self, guid: str) -> Draft | None:
        try:
            groups_answer = await self._nr(
                "list_entity_error_groups", {"guid": guid}, {"guid": GUID}
            )
        except (McpToolError, McpToolRefused):
            return None
        groups = list(_records(groups_answer))[:5]
        stack = ""
        try:
            errors_answer = await self._nr(
                "search_errors",
                {"guid": guid, "limit": 1},
                {"guid": GUID, "limit": ("limit", "max_results", "maxResults")},
            )
            first = next(_records(errors_answer), None) or {}
            stack = (
                _first(
                    first, "error.stack", "stackTrace", "stack_trace", "stack", "error.stackTrace"
                )
                or ""
            )
            message = _first(first, "error.message", "message", "errorMessage") or ""
            if message and not stack:
                stack = message
        except (McpToolError, McpToolRefused):
            pass
        if not groups and not stack:
            return Draft(kind="errors", title="Errors, last 24 h", body_md=_text(groups_answer))
        rows = [
            {
                "name": _first(g, "name", "message", "errorMessage", "error.message") or "Error",
                "count": _first(g, "count", "occurrences", "eventCount", "occurrenceCount"),
            }
            for g in groups
        ]
        top = rows[0] if rows else {"name": "Error", "count": None}
        lines = [f"- {r['name']}" + (f" · {r['count']}" if r["count"] else "") for r in rows]
        body = "\n".join(lines)
        if stack:
            body += f"\n\n```\n{stack}\n```"
        return Draft(
            kind="errors",
            title=f"{top['name']}" + (f" · {top['count']}" if top["count"] else ""),
            body_md=body,
            data={"groups": rows, "stack": stack},
        )

    async def _deployments(self, guid: str) -> Draft | None:
        try:
            answer = await self._nr("list_change_events", {"guid": guid}, {"guid": GUID})
        except (McpToolError, McpToolRefused):
            return None
        events = []
        for row in _records(answer):
            at = _time(_first(row, "timestamp", "createdAt", "time", "deployedAt"))
            what = (
                _first(
                    row, "description", "version", "changelog", "shortDescription", "deploymentType"
                )
                or "Deployment"
            )
            commit = _first(row, "commit", "commitSha", "revision")
            events.append({"at": at.isoformat() if at else None, "what": what, "commit": commit})
        if not events:
            return Draft(
                kind="deployments",
                title="Deployments, last 24 h",
                body_md=_text(answer) or "None in the last 24 hours.",
            )
        lines = [
            f"- {e['at'] or '?'} · {e['what']}" + (f" · {e['commit']}" if e["commit"] else "")
            for e in events[:20]
        ]
        return Draft(
            kind="deployments",
            title=f"{len(events)} deployment{'s' if len(events) != 1 else ''}, last 24 h",
            body_md="\n".join(lines),
            data={"events": events[:20]},
        )


# --- reading answers --------------------------------------------------------------------


def _records(answer: object) -> Iterator[dict[str, Any]]:
    """Every dict that looks like a record: the items of the first list of dicts found."""
    if isinstance(answer, list):
        dicts = [x for x in answer if isinstance(x, dict)]
        if dicts:
            yield from dicts
            return
    if isinstance(answer, Mapping):
        for key in (
            "results",
            "data",
            "entities",
            "items",
            "issues",
            "incidents",
            "events",
            "errorGroups",
            "error_groups",
            "changes",
            "nrql",
        ):
            if key in answer:
                inner = list(_records(answer[key]))
                if inner:
                    yield from inner
                    return
        for value in answer.values():
            inner = list(_records(value))
            if inner:
                yield from inner
                return
        if any(isinstance(v, str | int | float) for v in answer.values()) and "text" not in answer:
            yield dict(answer)


def _first(record: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        value = record.get(name)
        if value not in (None, "", []):
            return value
    return None


def _first_list(record: Mapping[str, Any], *names: str) -> list[str]:
    value = _first(record, *names)
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        out = []
        for v in value:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, Mapping) and isinstance(v.get("guid"), str):
                out.append(v["guid"])
        return out
    return []


def _facts(record: Mapping[str, Any]) -> str:
    """Plain ``key: value`` lines (the tab shows text, not markdown)."""
    return "\n".join(
        f"{k}: {v}" for k, v in record.items() if isinstance(v, str | int | float | bool)
    )[:4000]


def _text(answer: object) -> str:
    if isinstance(answer, Mapping) and isinstance(answer.get("text"), str):
        return str(answer["text"])
    return ""


def _time(raw: object) -> datetime | None:
    if isinstance(raw, int | float):
        seconds = raw / 1000 if raw > 10**11 else raw
        return datetime.fromtimestamp(seconds, UTC)
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _from_guid(guid: str) -> tuple[str | None, str | None]:
    """A New Relic entity GUID is base64 of ``account|domain|type|id``."""
    try:
        padded = guid + "=" * (-len(guid) % 4)
        parts = base64.b64decode(padded, altchars=b"-_").decode().split("|")
    except (ValueError, UnicodeDecodeError):
        return None, None
    if len(parts) >= 3 and parts[0].isdigit():
        return parts[0], parts[2]
    return None, None


def _plural(n: int, word: str) -> str:
    return word if n == 1 else f"{word}s"
