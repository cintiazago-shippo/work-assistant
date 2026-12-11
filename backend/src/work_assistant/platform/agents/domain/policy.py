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


def _mcp_tool(
    tool: str, read_only_tools: frozenset[str], blocked_tools: frozenset[str]
) -> PolicyDecision:
    if tool in blocked_tools:  # a read-only server's tool that writes (M2-D17)
        server = tool.split("__")[1] if tool.count("__") >= 2 else "this server"
        return PolicyDecision(Verdict.DENY, "write", f"{server} is read-only for agent runs")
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
    for rule in (_git, _github, _remove):
        decision = rule(words, joined, workspace)
        if decision is not None:
            return decision
    for prefix in (*SAFE_COMMANDS, *allowlist):
        if joined == prefix or joined.startswith(prefix + " "):
            return PolicyDecision(Verdict.ALLOW, "shell command", f"'{prefix}' is allowed")
    return PolicyDecision(Verdict.ASK, "shell command", joined)


_FORCE_FLAGS = frozenset({"-f", "--force", "--force-with-lease", "--delete", "-d"})


def _git(words: list[str], joined: str, workspace: str | None) -> PolicyDecision | None:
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


def _github(words: list[str], joined: str, workspace: str | None) -> PolicyDecision | None:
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


def _mcp(tool: str) -> PolicyDecision:
    _, server, name = [*tool.split("__", 2), "", ""][:3]
    label = f"{server}: {name}"
    if _MCP_READ.match(name):
        return PolicyDecision(Verdict.ALLOW, "read", f"{label} only reads")
    if _MCP_DELETE.match(name) or "merge" in name:
        return PolicyDecision(Verdict.DENY, label, "deleting or merging via MCP is not allowed")
    return PolicyDecision(Verdict.ASK, label, f"{label} changes something outside the app")
