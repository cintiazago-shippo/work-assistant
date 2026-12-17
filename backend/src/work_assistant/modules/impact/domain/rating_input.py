"""What the ``complexity-rater`` gets for one delivery (F8 "Agents & MCP", S3.5.3). Pure Python.

A PR: its description, size, file list and up to 400 lines of the most-changed files' diffs
(lock, generated, minified and vendored files are skipped). A ticket: its fields, description
and its PRs' titles and sizes. Never review comments, reviewers or cycle time: complexity is
about the work, not how the review went.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from work_assistant.modules.impact.domain.delivery import Delivery
from work_assistant.modules.impact.domain.metrics import is_test_file

MAX_TEXT = 4000
MAX_FILES = 100
MAX_DIFF_LINES = 400

_SKIPPED = re.compile(
    r"(^|/)(node_modules|vendor|third_party|dist|build|generated|__generated__)/"
    r"|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|Cargo\.lock"
    r"|go\.sum|Gemfile\.lock|composer\.lock)$"
    r"|\.(lock|min\.js|min\.css|snap|map)$|_pb2\.py$|\.pb\.go$"
)


@dataclass(frozen=True, slots=True)
class ChangedFile:
    path: str
    additions: int
    deletions: int
    patch: str | None = None


def is_skipped_for_diffs(path: str) -> bool:
    """Lock, generated, minified and vendored files: their diffs say nothing of the work."""
    return bool(_SKIPPED.search(path))


def pr_input(item: Delivery, body: str, files: Sequence[ChangedFile]) -> dict[str, Any]:
    by_change = sorted(files, key=lambda f: (-(f.additions + f.deletions), f.path))
    size = item.size
    return {
        "kind": "pull_request",
        "pr": item.external_id,
        "title": item.title,
        "description": _cut(body, MAX_TEXT),
        "stacked": item.stacked,
        "size": {
            "additions": size.additions,
            "deletions": size.deletions,
            "files": size.files,
            "test_files": size.test_files,
        },
        "tickets": list(item.jira_keys or ()),
        "files": [
            {
                "path": f.path,
                "additions": f.additions,
                "deletions": f.deletions,
                **({"test": True} if is_test_file(f.path) else {}),
            }
            for f in by_change[:MAX_FILES]
        ],
        **({"more_files": len(by_change) - MAX_FILES} if len(by_change) > MAX_FILES else {}),
        "diffs": most_changed_diffs(by_change),
    }


def most_changed_diffs(
    files: Sequence[ChangedFile], max_lines: int = MAX_DIFF_LINES
) -> list[dict[str, Any]]:
    """The most-changed files' diffs, biggest first, until ``max_lines`` lines in all."""
    left = max_lines
    picked: list[dict[str, Any]] = []
    for f in sorted(files, key=lambda f: (-(f.additions + f.deletions), f.path)):
        if left <= 0:
            break
        if not f.patch or is_skipped_for_diffs(f.path):
            continue
        lines = f.patch.splitlines()
        shown = lines[:left]
        left -= len(shown)
        picked.append(
            {
                "path": f.path,
                "diff": "\n".join(shown),
                **({"cut": len(lines) - len(shown)} if len(shown) < len(lines) else {}),
            }
        )
    return picked


def ticket_input(
    item: Delivery, description: str | None, prs: Sequence[Delivery]
) -> dict[str, Any]:
    t = item.ticket
    return {
        "kind": "jira_ticket",
        "key": item.external_id,
        "title": item.title,
        "type": t.issue_type if t else None,
        "priority": t.priority if t else None,
        "points": t.points if t else None,
        "epic": t.epic_title or t.epic_key if t else None,
        "description": _cut(description or "", MAX_TEXT),
        "pull_requests": [
            {
                "pr": pr.external_id,
                "title": pr.title,
                "additions": pr.size.additions,
                "deletions": pr.size.deletions,
                "files": pr.size.files,
                "test_files": pr.size.test_files,
                "stacked": pr.stacked,
            }
            for pr in prs
        ],
    }


def _cut(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " […]"
