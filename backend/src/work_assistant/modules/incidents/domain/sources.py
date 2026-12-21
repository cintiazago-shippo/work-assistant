"""Where an investigation's signals come from (F2 INC-FR-01, M6-D1). Pure Python: no I/O.

A pasted link or key becomes a ``SourceRef``: Jira, New Relic, incident.io or Slack.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlparse

from work_assistant.shared_kernel.domain.errors import InvalidValue

SYSTEMS = ("jira", "newrelic", "incidentio", "slack")
STATES = ("pending", "collecting", "collected", "failed", "not_connected")
NOT_A_SOURCE = "Not a Jira key or a New Relic, incident.io or Slack link"

_JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9_]{1,19}-[1-9]\d{0,7}$")
_JIRA_BROWSE = re.compile(r"/browse/([A-Z][A-Z0-9_]{1,19}-[1-9]\d{0,7})")
_JIRA_SELECTED = re.compile(r"selectedIssue=([A-Z][A-Z0-9_]{1,19}-[1-9]\d{0,7})")
_NR_GUID = re.compile(r"[A-Za-z0-9+/=_-]{20,}")
_NR_ISSUE = re.compile(r"/(issues|incidents|alerts)/([A-Za-z0-9-]{6,})", re.IGNORECASE)
_INCIDENT_IO = re.compile(r"^/[^/]+/incidents/([A-Za-z0-9_-]+)")
_SLACK = re.compile(r"^/archives/([CGD][A-Z0-9]{6,})/p(\d{10})(\d{6})$")


@dataclass(frozen=True, slots=True)
class SourceRef:
    system: str
    #: CET-123 · the New Relic entity guid or issue id · the incident id · ``C…/<ts>``
    key: str
    url: str
    label: str
    #: For New Relic: ``entity``, ``error``, ``issue`` or ``alert``; else empty.
    detail: str = ""
    #: Collection (S6.2): ``pending``, ``collecting``, ``collected``, ``failed``,
    #: ``not_connected``.
    state: str = "pending"
    reason: str | None = None
    collected_at: datetime | None = None
    took_ms: int | None = None

    @property
    def ref(self) -> str:
        """``system:key``: what its signals point back to."""
        return f"{self.system}:{self.key}"

    @property
    def alerting(self) -> bool:
        """An alert or an incident on its own (opens an investigation of kind incident)."""
        return self.system == "incidentio" or (
            self.system == "newrelic" and self.detail in ("issue", "alert")
        )


def parse_source(text: str) -> SourceRef:
    """A pasted link or key. Raises ``InvalidValue`` with ``NOT_A_SOURCE``."""
    raw = text.strip()
    if _JIRA_KEY.match(raw.upper()) and raw.upper() == raw:
        return SourceRef("jira", raw, "", raw)
    url = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (url.hostname or "").lower()
    if not host or " " in raw:
        raise InvalidValue(NOT_A_SOURCE)
    link = url.geturl()
    if host.endswith(".atlassian.net") or host.startswith("jira."):
        found = _JIRA_BROWSE.search(url.path) or _JIRA_SELECTED.search(url.query)
        if found:
            return SourceRef("jira", found.group(1), link, found.group(1))
    elif host.endswith("newrelic.com"):
        return _new_relic(url.path, url.query, url.fragment, link)
    elif host == "app.incident.io":
        found = _INCIDENT_IO.match(url.path)
        if found:
            return SourceRef("incidentio", found.group(1), link, f"incident.io {found.group(1)}")
    elif host.endswith(".slack.com"):
        found = _SLACK.match(url.path)
        if found:
            channel, seconds, micros = found.groups()
            ts = f"{seconds}.{micros}"
            return SourceRef("slack", f"{channel}/{ts}", link, f"Slack thread in {channel}")
    raise InvalidValue(NOT_A_SOURCE)


def _new_relic(path: str, query: str, fragment: str, link: str) -> SourceRef:
    issue = _NR_ISSUE.search(path) or _NR_ISSUE.search(unquote(fragment))
    if issue:
        kind = "alert" if issue.group(1).lower() == "alerts" else "issue"
        return SourceRef("newrelic", issue.group(2), link, f"New Relic {kind}", kind)
    params = parse_qs(query)
    error = "errors-inbox" in path or "errors-inbox" in fragment or "errors" in path
    for key in ("entityGuid", "guid", "entity_guid"):
        if params.get(key):
            guid = params[key][0]
            detail = "error" if error else "entity"
            return SourceRef("newrelic", guid, link, f"New Relic {detail}", detail)
    for part in path.split("/"):
        if _NR_GUID.fullmatch(part) and not part.isdigit():
            detail = "error" if error else "entity"
            return SourceRef("newrelic", part, link, f"New Relic {detail}", detail)
    raise InvalidValue(NOT_A_SOURCE)
