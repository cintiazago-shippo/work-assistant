"""Which MCP tools only read (M2-D17): runs may use only these on a read-only server."""

import re

#: First word of a tool name that reads.
READ_VERBS = frozenset(
    {
        "get",
        "list",
        "search",
        "fetch",
        "read",
        "lookup",
        "find",
        "query",
        "describe",
        "discover",
        "show",
        "view",
        "count",
        "check",
        "explain",
        "summarize",
        "whoami",
    }
)
_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")


def words(name: str) -> list[str]:
    """``executeRead`` → ``["execute", "read"]``; ``get_issue`` → ``["get", "issue"]``."""
    return [w.lower() for w in _WORDS.findall(name)]


def is_read_tool(name: str, read_only_hint: bool = False) -> bool:
    """The server says so (``readOnlyHint``), or the name says so: it starts with a read
    verb, is ``execute<Read…>``, or ends in ``Info`` (``atlassianUserInfo``)."""
    if read_only_hint:
        return True
    parts = words(name)
    if not parts:
        return False
    if parts[0] in READ_VERBS:
        return True
    if parts[0] == "execute" and len(parts) > 1 and parts[1] == "read":
        return True
    return parts[-1] == "info"
