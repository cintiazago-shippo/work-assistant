"""Repositories for tasks: suggestions and rules (TSK-FR-02, M3-D9)."""

from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.modules.tasks.domain.repos import (
    LocalRepo,
    RepoUse,
    TaskRepo,
    suggest,
    words,
)
from work_assistant.modules.tasks.domain.task import JiraSnapshot, Task, TaskReposChanged
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

NOW = datetime(2026, 12, 14, 19, 0, tzinfo=UTC)
ROOT = "/Users/cintia/dev/projects"


def repo(name: str, folder: str = "") -> LocalRepo:
    return LocalRepo(f"{ROOT}/{folder}{name}", name, "main", f"goshippo/{name}")


API, DASHBOARDS, LABELS, MANIFESTS, RATING = (
    repo("api"),
    repo("partner-dashboards"),
    repo("label-service", "shippo/"),
    repo("manifestService"),
    repo("rating"),
)
ALL = [API, DASHBOARDS, LABELS, MANIFESTS, RATING]


def names(found: list) -> list[str]:  # type: ignore[type-arg]
    return [s.repo.name for s in found]


def test_words_split_case_styles_and_drop_short_ones() -> None:
    assert words("partner-dashboards manifestService label_service CET-88 a") == {
        "partner", "dashboard", "manifest", "service", "label", "cet",
    }  # fmt: skip


def test_tsk_fr_02_repos_used_before_for_the_project_come_first() -> None:
    used = {
        RATING.path: RepoUse(uses=1, last_used_at=NOW),
        API.path: RepoUse(uses=4, last_used_at=NOW - timedelta(days=9)),
    }
    found = suggest(ALL, text="Add a tab", project="CET", used=used)

    assert names(found)[:2] == ["api", "rating"]  # more uses first
    assert found[0].reasons == ("Used 4 times for CET",)
    assert found[1].reasons == ("Used once for CET",)
    assert {s.score for s in found[2:]} == {0}


def test_tsk_fr_02_components_labels_and_words_rank_matching_repos() -> None:
    found = suggest(
        ALL,
        text="Partner instrumentation for /manifests requests: add a dashboard tab",
        components=["manifests"],
        labels=["label-purchase"],
    )

    assert names(found)[:3] == ["manifestService", "label-service", "partner-dashboards"]
    # "manifests" is in the text too, but the component already counted that word
    assert [s.score for s in found[:3]] == [40, 25, 20]
    assert found[0].reasons == ("Matches component manifests",)
    assert found[1].reasons == ("Matches label label-purchase",)
    assert found[2].reasons == ("Ticket mentions “dashboard”, “partner”",)
    assert found[-1].score == 0


def test_generic_words_say_nothing() -> None:
    assert suggest([API, repo("common-lib")], text="Fix the API service bug")[0].score == 0


def test_ties_keep_a_stable_alphabetical_order() -> None:
    assert names(suggest([RATING, API, LABELS])) == ["api", "label-service", "rating"]


@pytest.mark.parametrize(
    ("path", "branch"), [("relative/path", "main"), ("/abs", "-x"), ("/abs", "a..b"), ("/abs", "")]
)
def test_a_task_repo_needs_an_absolute_path_and_a_branch_name(path: str, branch: str) -> None:
    with pytest.raises(InvalidValue):
        TaskRepo(path, "x", branch)


def task_repo(found: LocalRepo, branch: str = "main") -> TaskRepo:
    return TaskRepo(found.path, found.name, branch)


def test_tsk_fr_02_a_task_works_in_up_to_five_distinct_repos() -> None:
    jira = JiraSnapshot(key="CET-88", url="https://x/browse/CET-88", project="CET")
    task = Task.create(title="Partner instrumentation", jira=jira, at=NOW)
    task.pull_events()

    task.set_repos([task_repo(API), task_repo(DASHBOARDS, "develop")], NOW)
    [event] = task.pull_events()
    assert isinstance(event, TaskReposChanged)
    assert (event.paths, event.project) == ((API.path, DASHBOARDS.path), "CET")
    assert task.repos[1].base_branch == "develop"

    task.set_repos([task_repo(API), task_repo(DASHBOARDS, "develop")], NOW)
    assert task.pull_events() == []  # unchanged
    with pytest.raises(InvalidValue, match="once"):
        task.set_repos([task_repo(API), task_repo(API)], NOW)
    with pytest.raises(InvalidValue, match="at most 5"):
        task.set_repos([task_repo(repo(f"r{i}")) for i in range(6)], NOW)

    task.active_run_ids = ("run_1",)
    with pytest.raises(InvariantViolation, match="still running"):
        task.set_repos([], NOW)
