"""The day and its summary end to end (F6 PRF-FR-11, M4-D4, M4-D7, S4.1)."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from tests.support.fake_github import FakeGitHubState, fake_gh, running_fake_github
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.domain.ids import uuid7
from work_assistant.shared_kernel.infrastructure.db import Database

DAYS = "/api/v1/performance/days"
# The day coach without AI (S4.3): cites the "no_focus" fact, and one unknown fact.
SCRIPTED_COACH = """
id: day-coach
name: Day coach (scripted)
description: Test double.
runtime: scripted
workspace: none
prompt: "{{ instructions }}"
limits: {max_cost_usd: 0.08}
script:
  - delay: 0
  - cost: 0.01
  - output:
      suggestions:
        - title: Block a focus hour tomorrow
          why: You wrote about pings.
          facts: [no_focus]
          action: {type: todo, title: Block a focus hour, priority: high}
        - title: Plan less
          why: Made up.
          facts: [invented]
          action: {type: goal, title: Plan at most 5 todos}
        - title: Keep pings for the afternoon
          why: You wrote about pings.
          facts: [no_focus]
          action: {type: goal, title: Pings after 14:00, period: week}
  - summary: Suggested two things.
"""
ME = "cintiazago-shippo"


@pytest.fixture
def fake() -> Iterator[FakeGitHubState]:
    with running_fake_github() as state:
        yield state


@pytest.fixture
async def app(
    db: Database,
    migrated: str,
    fake: FakeGitHubState,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("WA_GH_CLI", str(fake_gh(tmp_path)))
    (tmp_path / "data" / "agents").mkdir(parents=True)
    (tmp_path / "data" / "agents" / "day-coach.yaml").write_text(SCRIPTED_COACH)
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="America/Sao_Paulo",
            data_dir=tmp_path / "data",
            github_api_url=fake.base_url,
            github_orgs="goshippo, shippo-labs",
            _env_file=None,
        )
    )
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        timeout=30,
    ) as c:
        yield c


async def add_todo(client: httpx.AsyncClient, text_: str) -> str:
    response = await client.post("/api/v1/todos", json={"text": text_})
    assert response.status_code == 201, response.text
    todo_id: str = response.json()["id"]
    return todo_id


async def today(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(f"{DAYS}/today")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_prf_fr_11_today_counts_todos_added_done_and_unfinished(
    client: httpx.AsyncClient,
) -> None:
    opened = await today(client)  # startup opened the day with an empty Today list
    assert opened["status"] == "open"
    assert opened["planned"] == []

    first = await add_todo(client, "Review the webhooks PR !high")
    await add_todo(client, "Reply to Ana")
    await client.post(f"/api/v1/todos/{first}:complete")

    day = await today(client)
    todos = day["summary"]["todos"]
    assert (todos["planned"], todos["done_total"], todos["added_done"]) == (0, 1, 1)
    assert [(t["title"], t["done"]) for t in todos["added"]] == [
        ("Review the webhooks PR", True),
        ("Reply to Ana", False),
    ]
    assert [t["title"] for t in todos["unfinished"]] == ["Reply to Ana"]
    assert day["summary"]["stats"]["todos_added"] == 2
    start = datetime.fromisoformat(day["start"])
    assert start.astimezone(UTC).time().hour == 7  # 04:00 in São Paulo


async def test_m4_d7_a_day_opened_later_takes_the_today_list(
    client: httpx.AsyncClient, db: Database
) -> None:
    await add_todo(client, "Write the CET-88 plan review")
    async with db.engine.begin() as conn:
        await conn.execute(text("DELETE FROM performance.daily_reviews"))

    day = await today(client)

    assert [p["title"] for p in day["planned"]] == ["Write the CET-88 plan review"]
    assert day["summary"]["todos"]["planned"] == 1
    assert day["summary"]["todos"]["added"] == []  # planned todos don't count as added


def item(number: int, repo: str, author: str, *, merged: bool = False) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "number": number,
        "title": f"PR {number}",
        "repository_url": f"https://api.github.com/repos/goshippo/{repo}",
        "user": {"login": author},
        "html_url": f"https://github.com/goshippo/{repo}/pull/{number}",
        "updated_at": now,
        "created_at": now,
        "pull_request": {"merged_at": now if merged else None},
    }


async def test_m4_d4_github_merged_opened_and_my_reviews(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {
        "merged": [item(87, "rateService", ME, merged=True)],
        "authored": [item(412, "rating", ME)],
        "reviewed": [item(405, "webhooks", "ana")],
    }
    mine = {
        "user": {"login": ME},
        "state": "APPROVED",
        "submitted_at": datetime.now(UTC).isoformat(),
    }
    fake.pulls[405] = {"reviews": [mine, "COMMENTED"]}

    response = await client.post(f"{DAYS}/today:refresh-github")
    assert response.status_code == 200, response.text
    github = response.json()["summary"]["github"]

    assert github["status"] == "ok"
    assert [(p["repo"], p["number"]) for p in github["merged"]] == [("goshippo/rateService", 87)]
    assert [p["number"] for p in github["opened"]] == [412]
    assert [(r["number"], r["author"], r["states"]) for r in github["reviews"]] == [
        (405, "ana", ["APPROVED"])
    ]
    day_queries = [q for q in fake.queries if "@me" in q and "review-requested" not in q]
    assert day_queries
    assert all("org:goshippo org:shippo-labs" in q for q in day_queries)
    stats = response.json()["summary"]["stats"]
    assert (stats["prs_merged"], stats["prs_opened"], stats["reviews"]) == (1, 1, 1)


async def test_github_unreachable_leaves_the_rest(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.token = "gho_other"  # gh's token is refused
    day = (await client.post(f"{DAYS}/today:refresh-github")).json()
    assert day["summary"]["github"]["status"] == "unavailable"
    assert "gh auth refresh" in day["summary"]["github"]["reason"]
    assert day["summary"]["stats"]["prs_merged"] is None
    assert day["status"] == "open"


async def test_past_future_and_bad_dates(client: httpx.AsyncClient) -> None:
    past = await client.get(f"{DAYS}/{date.today() - timedelta(days=30)}")
    assert past.status_code == 200
    assert past.json()["status"] == "none"
    future = await client.get(f"{DAYS}/{date.today() + timedelta(days=3)}")
    assert future.status_code == 422
    assert (await client.get(f"{DAYS}/yesterday")).status_code == 422


async def test_m4_d9_patch_saves_with_versions(client: httpx.AsyncClient) -> None:
    day = await today(client)
    response = await client.patch(
        f"{DAYS}/today",
        json={"went_well": "Planner nailed it", "energy": 4, "top3": [{"title": "Review #418"}]},
        headers={"If-Match": str(day["version"])},
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert (saved["went_well"], saved["energy"], saved["top3"]) == (
        "Planner nailed it",
        4,
        [{"title": "Review #418", "todo_id": None}],
    )
    stale = await client.patch(
        f"{DAYS}/today", json={"blockers": "x"}, headers={"If-Match": str(day["version"])}
    )
    assert stale.status_code == 412
    cleared = await client.patch(f"{DAYS}/today", json={"energy": None})
    assert cleared.json()["energy"] is None
    assert (await client.patch(f"{DAYS}/today", json={"energy": 9})).status_code == 422


async def test_m4_d3_close_applies_choices_and_reopen(client: httpx.AsyncClient) -> None:
    keep = await add_todo(client, "Reply to Ana")
    drop = await add_todo(client, "Book the dentist")
    later = await add_todo(client, "Update the runbook")
    day = await today(client)
    tomorrow = date.fromisoformat(day["tomorrow"])
    assert keep not in day["choices"]  # no choice made: it moves to tomorrow

    chosen = await client.put(f"{DAYS}/today/todos/{drop}/choice", json={"kind": "drop"})
    assert chosen.status_code == 200, chosen.text
    resched = str(tomorrow + timedelta(days=5))
    await client.put(
        f"{DAYS}/today/todos/{later}/choice", json={"kind": "reschedule", "due": resched}
    )
    bad = await client.put(f"{DAYS}/today/todos/{later}/choice", json={"kind": "reschedule"})
    assert bad.status_code == 422
    await client.patch(f"{DAYS}/today", json={"top3": [{"title": "Write the plan review"}]})

    closed = await client.post(f"{DAYS}/today:close")
    assert closed.status_code == 200, closed.text
    body = closed.json()
    assert body["status"] == "closed"
    assert body["applied"] == {
        "moved_tomorrow": 1,
        "rescheduled": 1,
        "dropped": 1,
        "skipped": 0,
        "top3_created": 1,
    }
    assert body["top3"][0]["todo_id"] is not None
    assert body["can_reopen"] is True

    upcoming = (await client.get("/api/v1/todos", params={"view": "upcoming"})).json()
    due = {t["title"]: t["due_date"] for t in upcoming["items"]}
    assert due["Reply to Ana"] == str(tomorrow)
    assert due["Update the runbook"] == resched
    assert due["Write the plan review"] == str(tomorrow)
    assert "Book the dentist" not in due

    kinds: list[str] = []
    for _ in range(50):  # the activity log is written from the outbox, a moment later
        kinds = [e["kind"] for e in (await client.get("/api/v1/activity")).json()["items"]]
        if "performance.day_closed" in kinds:
            break
        await asyncio.sleep(0.1)
    assert "performance.day_closed" in kinds

    assert (await client.patch(f"{DAYS}/today", json={"went_well": "x"})).status_code == 409
    reopened = await client.post(f"{DAYS}/today:reopen")
    assert reopened.json()["status"] == "open"


async def test_prf_fr_15_history(client: httpx.AsyncClient) -> None:
    await client.patch(f"{DAYS}/today", json={"went_well": "Good day", "energy": 5})
    await client.post(f"{DAYS}/today:close")
    day = await today(client)
    month = day["date"][:7]

    response = await client.get(DAYS, params={"month": month})

    assert response.status_code == 200, response.text
    history = response.json()
    (row,) = history["rows"]
    assert (row["status"], row["went_well"], row["energy"]) == ("closed", "Good day", 5)
    assert (history["days_closed"], history["energy_avg"]) == (1, 5.0)
    assert (await client.get(DAYS, params={"month": "2026-13"})).status_code == 422


async def wait_for(client: httpx.AsyncClient, done: Any) -> dict[str, Any]:
    day: dict[str, Any] = {}
    for _ in range(100):
        day = await today(client)
        if done(day):
            return day
        await asyncio.sleep(0.1)
    raise AssertionError(f"not reached: {day['coach']}")


async def test_prf_fr_13_the_day_coach_suggests_from_facts_and_add_makes_them(
    client: httpx.AsyncClient,
) -> None:
    first = await today(client)  # nothing stands out on an empty day: rules, no run
    assert (first["coach"]["source"], first["coach"]["runs"]) == ("rules", 0)
    assert first["coach"]["note"] == "Nothing stands out today."
    await client.patch(f"{DAYS}/today", json={"blockers": "Two incident pings after lunch"})

    ran = await client.post(f"{DAYS}/today/coach:run")
    assert ran.status_code == 200, ran.text
    day = await wait_for(client, lambda d: d["coach"]["status"] == "done")

    assert day["coach"]["source"] == "ai"
    assert [f["id"] for f in day["facts"]] == ["no_focus"]
    titles = [s["title"] for s in day["suggestions"]]
    assert titles == [
        "Block a focus hour tomorrow",
        "Keep pings for the afternoon",
    ]  # cited facts only
    assert day["coach"]["cost_usd"] == 0.01
    assert day["coach_runs_left"] == 2  # 3 runs a day, and $0.19 is left

    todo, goal = day["suggestions"]
    added = await client.post(f"{DAYS}/today/suggestions/{todo['id']}:add")
    assert added.status_code == 200, added.text
    assert added.json()["suggestions"][0]["state"] == "added"
    assert added.json()["suggestions"][0]["made"].startswith("Todo for ")
    upcoming = (await client.get("/api/v1/todos", params={"view": "upcoming"})).json()
    made = [t for t in upcoming["items"] if t["title"] == "Block a focus hour"]
    assert [(t["due_date"], t["priority"]) for t in made] == [(day["tomorrow"], "high")]

    week = await client.post(f"{DAYS}/today/suggestions/{goal['id']}:add")
    assert week.json()["suggestions"][1]["made"].startswith("Goal for the week of")
    again = await client.post(f"{DAYS}/today/suggestions/{goal['id']}:dismiss")
    assert again.status_code == 409  # added can't be dismissed

    month = (await client.get(DAYS, params={"month": day["date"][:7]})).json()
    assert (month["rows"][0]["suggestions_added"], month["rows"][0]["suggestions_shown"]) == (2, 2)


START = "/api/v1/performance/start"


async def test_dsh_fr_07_start_the_day_retakes_planned_and_adds_goals(
    client: httpx.AsyncClient,
) -> None:
    panel = (await client.get(START)).json()
    assert panel["due"] is True
    assert panel["overdue"] == []
    assert panel["unclosed"] is None

    await add_todo(client, "Reply to Ana")
    started = await client.post(
        START,
        json={"add_goals": [{"title": "Plan at most 4 todos"}, {"title": "PRs", "target": 2}]},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["due"] is False
    assert body["started_at"] is not None
    assert body["plan_limit"] == 4
    assert [(g["title"], g["kind"]) for g in body["goals"]] == [
        ("Plan at most 4 todos", "checkbox"),
        ("PRs", "counter"),
    ]
    assert [p["title"] for p in (await today(client))["planned"]] == ["Reply to Ana"]

    kinds: list[str] = []
    for _ in range(50):  # the activity log is written from the outbox, a moment later
        kinds = [e["kind"] for e in (await client.get("/api/v1/activity")).json()["items"]]
        if "performance.day_started" in kinds:
            break
        await asyncio.sleep(0.1)
    assert "performance.day_started" in kinds
    assert (await client.post(f"{START}:skip")).json()["due"] is False


async def test_m4_d8_skip_an_unclosed_day_and_m4_d12_pins(
    client: httpx.AsyncClient, db: Database
) -> None:
    day = await today(client)
    current = date.fromisoformat(day["date"])
    earlier = current - timedelta(days=1)
    async with db.engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO performance.daily_reviews (id, date, status, opened_at, planned, "
                "planned_at, version) SELECT :id, :d, 'open', opened_at, '[]', "
                "planned_at, 1 FROM performance.daily_reviews WHERE date = :c"
            ),
            {"id": uuid7(), "d": earlier, "c": current},
        )
    panel = (await client.get(START)).json()
    assert panel["unclosed"]["date"] == str(earlier)
    assert (await client.post(f"{DAYS}/{current}:skip")).status_code == 422
    assert (await client.post(f"{DAYS}/{earlier}:skip")).status_code == 204
    assert (await client.get(START)).json()["unclosed"] is None

    # Closing pins the typed top 3 on tomorrow (M4-D12)
    await client.patch(f"{DAYS}/today", json={"top3": [{"title": "Write the plan review"}]})
    assert (await client.post(f"{DAYS}/today:close")).status_code == 200
    async with db.engine.connect() as conn:
        pinned = (
            await conn.execute(text("SELECT title, pinned_on, pin_rank FROM todos.todos"))
        ).all()
    assert [(r.title, r.pinned_on, r.pin_rank) for r in pinned] == [
        ("Write the plan review", current + timedelta(days=1), 1)
    ]


REMINDER = "/api/v1/performance/reminder"


async def test_prf_fr_10_reminder_set_shown_once_and_answered_by_start(
    client: httpx.AsyncClient,
) -> None:
    first = (await client.get(REMINDER)).json()
    assert (first["answered"], first["enabled"], first["next_at"]) == (False, False, None)
    assert first["at"] == "18:00:00"
    assert first["weekdays"] == [0, 1, 2, 3, 4]

    started = await client.post(
        START, json={"reminder": {"enabled": True, "at": "00:00", "weekdays": list(range(7))}}
    )
    assert started.json()["reminder_asked"] is True
    view = (await client.get(REMINDER)).json()
    assert view["answered"] is True
    assert view["next_at"] is not None

    changed = await client.put(
        REMINDER, json={"enabled": True, "at": "04:00", "weekdays": [0, 1, 2, 3, 4, 5, 6]}
    )
    assert changed.status_code == 200, changed.text
    due = changed.json()  # 04:00 is the day's start: already past, so due now (M4-D14)
    assert due["message"] is not None
    shown = await client.post(f"{REMINDER}:shown", json={"day": due["day"]})
    assert shown.status_code == 200
    assert shown.json()["message"] is None
    assert (await client.post(f"{REMINDER}:shown", json={"day": due["day"]})).status_code == 409

    off = await client.put(REMINDER, json={"enabled": False})
    assert off.json()["next_at"] is None
    assert (await client.put(REMINDER, json={"enabled": True, "weekdays": []})).status_code == 422
