"""The closing snapshot of a day: its summary and what closing applied, as JSON (S4.2, P5)."""

from dataclasses import asdict
from datetime import date, datetime
from enum import Enum
from typing import Any

from work_assistant.modules.performance.application.days import (
    AgentsSection,
    Applied,
    DayStats,
    DaySummary,
    FailedRun,
    GitHubSection,
    GoalItem,
    GoalsSection,
    TaskEntry,
    TaskGroup,
    TodoItem,
    TodosSection,
)
from work_assistant.modules.performance.application.ports import PullRequestRow, ReviewRow
from work_assistant.shared_kernel.domain.values import PeriodKind

VERSION = 1


def _plain(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def to_json(summary: DaySummary, applied: Applied) -> dict[str, Any]:
    return {"v": VERSION, "summary": _plain(asdict(summary)), "applied": asdict(applied)}


def _time(raw: str | None) -> datetime | None:
    return datetime.fromisoformat(raw) if raw else None


def _pr(raw: dict[str, Any]) -> PullRequestRow:
    return PullRequestRow(raw["repo"], raw["number"], raw["title"], raw["url"], _at(raw["at"]))


def _at(raw: str) -> datetime:
    return datetime.fromisoformat(raw)


def _review(raw: dict[str, Any]) -> ReviewRow:
    return ReviewRow(
        raw["repo"],
        raw["number"],
        raw["title"],
        raw["url"],
        raw["author"],
        tuple(raw["states"]),
        _at(raw["at"]),
    )


def _todo(raw: dict[str, Any]) -> TodoItem:
    return TodoItem(raw["id"], raw["title"], raw["priority"], raw["done"])


def from_json(raw: dict[str, Any]) -> tuple[DaySummary, Applied]:
    s = raw["summary"]
    todos, goals, agents, github = s["todos"], s["goals"], s["agents"], s["github"]
    summary = DaySummary(
        stats=DayStats(**s["stats"]),
        todos=TodosSection(
            planned=todos["planned"],
            done_of_planned=todos["done_of_planned"],
            added=[_todo(t) for t in todos["added"]],
            added_done=todos["added_done"],
            done_total=todos["done_total"],
            unfinished=[_todo(t) for t in todos["unfinished"]],
        ),
        goals=GoalsSection(
            day=[
                GoalItem(
                    g["id"],
                    g["title"],
                    PeriodKind(g["period"]),
                    g["progress"],
                    g["target"],
                    g["achieved"],
                )
                for g in goals["day"]
            ],
            achieved_longer=list(goals["achieved_longer"]),
        ),
        tasks=[
            TaskGroup(
                g["task_id"],
                [TaskEntry(e["kind"], e["summary"], e["url"], _at(e["at"])) for e in g["entries"]],
            )
            for g in s["tasks"]
        ],
        agents=AgentsSection(
            runs=agents["runs"],
            cost_usd=agents["cost_usd"],
            failed=[FailedRun(f["run_id"], f["summary"], f["reason"]) for f in agents["failed"]],
        ),
        github=GitHubSection(
            status=github["status"],
            reason=github["reason"],
            checked_at=_time(github["checked_at"]),
            merged=[_pr(p) for p in github["merged"]],
            opened=[_pr(p) for p in github["opened"]],
            reviews=[_review(r) for r in github["reviews"]],
        ),
    )
    return summary, Applied(**raw.get("applied", {}))
