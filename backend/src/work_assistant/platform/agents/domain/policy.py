"""Approval policy (specs/04 §5, M2-D7): what an agent may do alone, what it must ask,
what it may never do. Pure: given a tool call, returns a verdict with a reason.

| Action                                              | Verdict |
|-----------------------------------------------------|---------|
| Read (files, search, web, MCP get/list/search and   | allow   |
| tools the server marks read-only)                   |         |
| Edit files inside the run's workspace                | allow   |
| Shell commands on the allowlist (tests, local git)   | allow   |
| Other shell, git push, PR (draft only), comments,    | ask     |
| ticket changes, MCP writes                           |         |
| Force push, deleting branches, rm -rf outside the    | deny    |
| workspace, merging PRs, MCP deletes, edits outside   |         |

**Jira guardrail (M3-D11, SEC-NFR-14)**: any change to a Jira ticket or comment on it —
Atlassian MCP write tools, ``acli`` / ``jira`` CLI writes, HTTP writes to
``*.atlassian.net`` — always asks, one action per approval, even when a profile's allowlist
or a server's read-only hint would allow it (and is denied while Atlassian is read-only).
"""

import posixpath
import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum


class Verdict(StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


_RANK = {Verdict.ALLOW: 0, Verdict.ASK: 1, Verdict.DENY: 2}


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    verdict: Verdict
    #: Short label shown on the approval card, e.g. "git push", "shell command".
    action: str
    reason: str


READ_TOOLS = frozenset(
    {"Read", "Glob", "Grep", "LS", "WebSearch", "WebFetch", "TodoWrite", "NotebookRead", "Task"}
)
EDIT_TOOLS = frozenset({"Edit", "MultiEdit", "Write", "NotebookEdit"})

#: Always allowed shell commands (prefixes), on top of the profile's allowlist.
SAFE_COMMANDS = (
    "ls", "pwd", "cat", "head", "tail", "wc", "grep", "rg", "find", "echo", "which",
    "git status", "git diff", "git log", "git show", "git add", "git commit",
    "git checkout", "git switch", "git restore", "git stash", "git fetch",
    "git branch", "git rev-parse", "git blame", "gh pr view", "gh pr diff",
    "gh pr checks", "gh pr list", "gh issue view", "gh repo view", "gh run view",
)  # fmt: skip

_SEPARATORS = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
_MCP_READ = re.compile(r"^(get|list|search|read|fetch|query|find|lookup|describe|view)")
_MCP_DELETE = re.compile(r"^(delete|remove|destroy|purge|archive)")


def decide(
    tool: str,
    tool_input: Mapping[str, object],
    *,
    workspace: str | None,
    shell_allowlist: Sequence[str] = (),
    read_only_tools: frozenset[str] = frozenset(),
    blocked_tools: frozenset[str] = frozenset(),
) -> PolicyDecision:
    if tool in READ_TOOLS:
        return PolicyDecision(Verdict.ALLOW, "read", "reading is always allowed")
    if tool in EDIT_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        return _edit(str(path), workspace)
    if tool == "Bash":
        return _shell(str(tool_input.get("command", "")), workspace, shell_allowlist)
    if tool.startswith("mcp__"):
        return _mcp_tool(tool, read_only_tools, blocked_tools)
    return PolicyDecision(Verdict.ASK, tool, f"{tool} is not covered by the policy")


# ------------------------------------------------------------------ read-only profiles (M3-D7)

#: Shell commands a read-only agent may run (prefixes). Nothing that writes, even locally.
READ_ONLY_COMMANDS = (
    "ls", "pwd", "cat", "head", "tail", "wc", "grep", "rg", "find", "echo", "which", "tree",
    "file", "stat", "du", "sort", "uniq", "cut",
    "git status", "git diff", "git log", "git show", "git rev-parse", "git blame",
    "git ls-files", "git ls-tree", "git grep", "git shortlog", "git describe",
    "git branch --list", "git branch -a", "git branch -r",
    "gh pr view", "gh pr diff", "gh pr checks", "gh pr list", "gh issue view",
    "gh repo view", "gh run view",
)  # fmt: skip
_READ_ONLY = "this agent only reads (M3-D7)"
_FIND_WRITES = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fls"})


def decide_read_only(
    tool: str,
    tool_input: Mapping[str, object],
    *,
    read_only_tools: frozenset[str] = frozenset(),
    blocked_tools: frozenset[str] = frozenset(),
) -> PolicyDecision:
    """For read-only profiles (planner): reads are allowed, everything else is **denied**
    without asking — the agent goes on with what it can read."""
    if tool in READ_TOOLS:
        return PolicyDecision(Verdict.ALLOW, "read", "reading is always allowed")
    if tool == "Bash":
        return _read_only_shell(str(tool_input.get("command", "")))
    if tool.startswith("mcp__"):
        decision = _mcp_tool(tool, read_only_tools, blocked_tools)
        if decision.verdict is Verdict.ALLOW:
            return decision
        return PolicyDecision(Verdict.DENY, decision.action, f"{decision.reason}; {_READ_ONLY}")
    return PolicyDecision(Verdict.DENY, tool, _READ_ONLY)


def _read_only_shell(command: str) -> PolicyDecision:
    if any(c in command for c in (">", "`", "$(")):  # redirects and substitutions write/run
        return PolicyDecision(Verdict.DENY, "shell command", f"{command}: {_READ_ONLY}")
    parts = [p for p in _SEPARATORS.split(command.strip()) if p]
    for part in parts or [""]:
        words = _words(part)
        joined = " ".join(words)
        if words[:1] == ["find"] and _FIND_WRITES & set(words):
            return PolicyDecision(Verdict.DENY, "shell command", f"{joined}: {_READ_ONLY}")
        if not any(joined == p or joined.startswith(p + " ") for p in READ_ONLY_COMMANDS):
            return PolicyDecision(Verdict.DENY, "shell command", f"{joined}: {_READ_ONLY}")
    return PolicyDecision(Verdict.ALLOW, "read", "a read-only command")


def _mcp_tool(
    tool: str, read_only_tools: frozenset[str], blocked_tools: frozenset[str]
) -> PolicyDecision:
    if tool in blocked_tools:  # a read-only server's tool that writes (M2-D17)
        server = tool.split("__")[1] if tool.count("__") >= 2 else "this server"
        return PolicyDecision(Verdict.DENY, "write", f"{server} is read-only for agent runs")
    jira = _jira_mcp(tool)
    if jira is not None:  # before the server's hints: they can't waive the guardrail
        return jira
    if tool in read_only_tools:
        return PolicyDecision(Verdict.ALLOW, "read", "the server marks this tool read-only")
    return _mcp(tool)


def _inside(path: str, workspace: str) -> bool:
    root = posixpath.normpath(workspace)
    target = posixpath.normpath(path if posixpath.isabs(path) else posixpath.join(root, path))
    return target == root or target.startswith(root + "/")


def _edit(path: str, workspace: str | None) -> PolicyDecision:
    if workspace is None:
        return PolicyDecision(Verdict.ASK, "edit file", f"edit {path} (this run has no workspace)")
    if path and _inside(path, workspace):
        return PolicyDecision(Verdict.ALLOW, "edit file", "inside the run's workspace")
    return PolicyDecision(
        Verdict.DENY, "edit file", f"{path or 'that file'} is outside the run's workspace"
    )


def _shell(command: str, workspace: str | None, allowlist: Sequence[str]) -> PolicyDecision:
    parts = [p for p in _SEPARATORS.split(command.strip()) if p]
    if not parts:
        return PolicyDecision(Verdict.ASK, "shell command", "empty command")
    decisions = [_one_command(p, workspace, allowlist) for p in parts]
    return max(decisions, key=lambda d: _RANK[d.verdict])


def _words(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def _one_command(command: str, workspace: str | None, allowlist: Sequence[str]) -> PolicyDecision:
    words = _words(command)
    joined = " ".join(words)
    for rule in (_jira_shell, _git, _github, _remove):
        decision = rule(words, joined, workspace)
        if decision is not None:
            return decision
    for prefix in (*SAFE_COMMANDS, *allowlist):
        if joined == prefix or joined.startswith(prefix + " "):
            return PolicyDecision(Verdict.ALLOW, "shell command", f"'{prefix}' is allowed")
    return PolicyDecision(Verdict.ASK, "shell command", joined)


_FORCE_FLAGS = frozenset({"-f", "--force", "--force-with-lease", "--delete", "-d"})


_GIT_GLOBAL_WITH_VALUE = frozenset({"-c", "-C", "--git-dir", "--work-tree", "--namespace"})


def _git_words(words: list[str]) -> list[str]:
    """``git <subcommand> …`` without git's global options (``git -c k=v push`` is a push)."""
    if words[:1] != ["git"]:
        return words
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option in _GIT_GLOBAL_WITH_VALUE and rest:
            rest.pop(0)
    return ["git", *rest]


def _git(words: list[str], joined: str, workspace: str | None) -> PolicyDecision | None:
    words = _git_words(words)
    if words[:2] == ["git", "push"]:
        refspecs = [w for w in words[2:] if not w.startswith("-")]
        if _FORCE_FLAGS & set(words) or any(w.startswith((":", "+")) for w in refspecs):
            return PolicyDecision(
                Verdict.DENY, "force push", "force pushes and remote deletes are never allowed"
            )
        return PolicyDecision(Verdict.ASK, "git push", joined)
    if words[:2] == ["git", "branch"] and {"-D", "-d", "--delete"} & set(words):
        return PolicyDecision(Verdict.DENY, "delete branch", "deleting branches is never allowed")
    return None


def _gh_words(words: list[str]) -> list[str]:
    """``gh <command> …`` without ``-R/--repo <repo>`` in front of the command."""
    if words[:1] != ["gh"]:
        return words
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option in ("-R", "--repo") and rest:
            rest.pop(0)
    return ["gh", *rest]


def _github(words: list[str], joined: str, workspace: str | None) -> PolicyDecision | None:
    words = _gh_words(words)
    if words[:1] != ["gh"] or len(words) < 3 or words[1] not in ("pr", "issue", "api"):
        return None
    if words[1:3] == ["pr", "create"]:
        if "--draft" in words or "-d" in words:
            return PolicyDecision(Verdict.ASK, "pull request", joined)
        return PolicyDecision(
            Verdict.DENY, "pull request", "pull requests are opened as drafts: add --draft"
        )
    if words[1:3] == ["pr", "merge"]:
        return PolicyDecision(Verdict.DENY, "merge", "agents never merge pull requests")
    if words[2] in ("view", "diff", "checks", "list", "status"):
        return PolicyDecision(Verdict.ALLOW, "read", "reading GitHub")
    return PolicyDecision(Verdict.ASK, "GitHub change", joined)


def _remove(words: list[str], joined: str, workspace: str | None) -> PolicyDecision | None:
    recursive = any(w.startswith("-") and "r" in w.lower() for w in words[1:])
    if words[:1] != ["rm"] or not recursive:
        return None
    targets = [w for w in words[1:] if not w.startswith("-")]
    outside = (
        workspace is None
        or not targets
        or any(w.startswith("~") or not _inside(w, workspace) for w in targets)
    )
    if outside:
        return PolicyDecision(
            Verdict.DENY, "delete files", "recursive deletes outside the workspace are not allowed"
        )
    return PolicyDecision(Verdict.ALLOW, "delete files", "inside the run's workspace")


# ------------------------------------------------------------------ Jira guardrail (M3-D11)

JIRA_CHANGE = "Jira change"
_JIRA_ASK = "Jira tickets change only with your approval of this one action (M3-D11)"
_CAMEL = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")
_WRITE_WORDS = frozenset(
    {
        "add", "create", "edit", "update", "transition", "move", "assign", "delete",
        "remove", "link", "comment", "worklog", "set", "put", "post", "patch", "write",
        "destructive", "publish", "clone", "archive", "rank", "attach", "vote", "watch",
    }
)  # fmt: skip
_READ_WORDS = frozenset({"view", "search", "list", "get", "show", "info", "read", "fetch"})
_JIRA_WORDS = frozenset({"jira", "workitem"})  # generic words (issue, comment) only on Jira servers
_HTTP_CLIENTS = frozenset({"curl", "wget", "http", "https", "xh", "xhs", "httpie"})
_HTTP_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _name_words(name: str) -> set[str]:
    return {w.lower() for part in re.split(r"[_\-\s.]+", name) for w in _CAMEL.findall(part)}


def _jira_mcp(tool: str) -> PolicyDecision | None:
    _, server, name = [*tool.split("__", 2), "", ""][:3]
    words = _name_words(name)
    jira_server = any(s in server.lower() for s in ("atlassian", "jira"))
    if not (jira_server or words & _JIRA_WORDS) or not words & _WRITE_WORDS:
        return None
    return PolicyDecision(Verdict.ASK, JIRA_CHANGE, f"{server}: {name}. {_JIRA_ASK}")


def _jira_shell(words: list[str], joined: str, workspace: str | None) -> PolicyDecision | None:
    if not words:
        return None
    command = posixpath.basename(words[0])
    if command in ("acli", "jira"):
        lowered = {w.lower() for w in words[1:] if not w.startswith("-")}
        if lowered & _WRITE_WORDS or not lowered & _READ_WORDS:
            return PolicyDecision(Verdict.ASK, JIRA_CHANGE, f"{joined}. {_JIRA_ASK}")
        return None
    if (
        command in _HTTP_CLIENTS
        and any("atlassian.net" in w for w in words)
        and _http_writes(command, words)
    ):
        return PolicyDecision(Verdict.ASK, JIRA_CHANGE, f"{joined}. {_JIRA_ASK}")
    return None


def _http_writes(command: str, words: list[str]) -> bool:
    checks = {"curl": _curl_writes, "wget": _wget_writes}
    return any(checks.get(command, _httpie_writes)(words, i) for i in range(1, len(words)))


def _curl_writes(words: list[str], i: int) -> bool:
    word = words[i]
    flag, _, value = word.partition("=")
    if flag in ("-X", "--request"):
        method = value or (words[i + 1] if i + 1 < len(words) else "")
        return method.upper() not in ("GET", "HEAD")
    if word.startswith("-X") and len(word) > 2:
        return word[2:].upper() not in ("GET", "HEAD")
    data_flags = ("--data", "--json", "--form", "--upload-file")
    return flag.startswith(data_flags) or flag in ("-d", "-F", "-T")


def _wget_writes(words: list[str], i: int) -> bool:
    return words[i].startswith(("--post-", "--body-", "--method"))


def _httpie_writes(words: list[str], i: int) -> bool:
    """An explicit write method, or request items (``key=value``, ``key:=json``)."""
    word = words[i]
    if word.upper() in _HTTP_WRITE_METHODS:
        return True
    return not word.startswith("-") and "atlassian.net" not in word and "=" in word


def _mcp(tool: str) -> PolicyDecision:
    _, server, name = [*tool.split("__", 2), "", ""][:3]
    label = f"{server}: {name}"
    if _MCP_READ.match(name):
        return PolicyDecision(Verdict.ALLOW, "read", f"{label} only reads")
    if _MCP_DELETE.match(name) or "merge" in name:
        return PolicyDecision(Verdict.DENY, label, "deleting or merging via MCP is not allowed")
    return PolicyDecision(Verdict.ASK, label, f"{label} changes something outside the app")
