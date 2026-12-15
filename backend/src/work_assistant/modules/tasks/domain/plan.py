"""A task's plan (F3 TSK-FR-03, M3-D6): the planner's proposal, which I edit and approve.

Pure Python. A plan is a value: every planner run or edit makes a new one with the next
``version``; approving marks the version I read (an edit needs a new approval, S3.4).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_STEPS = 10
MAX_STEP_TITLE = 200
MAX_TEXT = 50_000
MAX_ITEMS = 30
MAX_ITEM = 1_000
MAX_FILES = 50

#: ``source`` of a plan I wrote or edited (otherwise: the planner run's id).
ME = "me"


@dataclass(frozen=True, slots=True)
class PlanStep:
    n: int
    title: str
    description_md: str
    acceptance_criteria: tuple[str, ...]
    #: The task repo this step changes (a path from ``Task.repos``).
    repo_path: str
    files: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Plan:
    version: int
    summary: str
    spec_md: str
    acceptance_criteria: tuple[str, ...]
    risks: tuple[str, ...]
    steps: tuple[PlanStep, ...]
    #: The planner run that wrote it, or ``"me"``.
    source: str
    created_at: datetime
    approved_at: datetime | None = None
    #: Acceptance criteria I ticked on the Progress tab (indexes, S3.5); a new version
    #: starts unticked.
    checked: tuple[int, ...] = ()

    @property
    def approved(self) -> bool:
        return self.approved_at is not None

    def approve(self, at: datetime) -> "Plan":
        return replace(self, approved_at=at)

    def same_content(self, other: "Plan") -> bool:
        return _content(self) == _content(other)


def _content(plan: Plan) -> tuple[object, ...]:
    return (plan.summary, plan.spec_md, plan.acceptance_criteria, plan.risks, plan.steps)


# ----------------------------------------------------------------------------- building


@dataclass(frozen=True, slots=True)
class StepDraft:
    """A step as written by the planner or by me, before it is checked."""

    title: str
    description_md: str = ""
    acceptance_criteria: Sequence[str] = ()
    #: A repo's path, its name, or its folder name in the planner's workspace.
    repo: str = ""
    files: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class PlanDraft:
    summary: str = ""
    spec_md: str = ""
    acceptance_criteria: Sequence[str] = ()
    risks: Sequence[str] = ()
    steps: Sequence[StepDraft] = ()


def build_plan(
    draft: PlanDraft,
    repos: Sequence[TaskRepo],
    *,
    version: int,
    source: str,
    at: datetime,
) -> Plan:
    """Checks a draft against the task's repos: 1-10 steps, each in one of the repos,
    numbered from 1 in order. Raises ``InvalidValue`` with what is wrong."""
    if not repos:
        raise InvalidValue("pick the task's repositories before planning")
    if not 1 <= len(draft.steps) <= MAX_STEPS:
        raise InvalidValue(f"a plan has 1 to {MAX_STEPS} steps")
    steps = tuple(_step(n, s, repos) for n, s in enumerate(draft.steps, start=1))
    return Plan(
        version=version,
        summary=_text(draft.summary, MAX_TEXT, "summary"),
        spec_md=_text(draft.spec_md, MAX_TEXT, "spec"),
        acceptance_criteria=_items(draft.acceptance_criteria, "acceptance criteria"),
        risks=_items(draft.risks, "risks"),
        steps=steps,
        source=source,
        created_at=at,
    )


def draft_from_output(output: Mapping[str, object]) -> PlanDraft:
    """The planner's structured output (profile ``planner``) as a draft."""
    raw_steps = output.get("steps")
    if not isinstance(raw_steps, list):
        raise InvalidValue("the planner returned no steps")
    steps = []
    for raw in raw_steps:
        if not isinstance(raw, Mapping):
            raise InvalidValue("the planner returned a step that isn't an object")
        steps.append(
            StepDraft(
                title=str(raw.get("title", "")),
                description_md=str(raw.get("description_md", "")),
                acceptance_criteria=_strings(raw.get("acceptance_criteria")),
                repo=str(raw.get("repo", "")),
                files=_strings(raw.get("files")),
            )
        )
    return PlanDraft(
        summary=str(output.get("summary", "")),
        spec_md=str(output.get("spec_md", "")),
        acceptance_criteria=_strings(output.get("acceptance_criteria")),
        risks=_strings(output.get("risks")),
        steps=tuple(steps),
    )


def repo_folders(repos: Sequence[TaskRepo]) -> list[str]:
    """The folder each repo gets in the planner's workspace: its folder name, ``-2``…
    when two share one (the same rule as the agents platform's read-only workspaces)."""
    names: list[str] = []
    for repo in repos:
        base = repo.path.rstrip("/").rsplit("/", 1)[-1] or "repo"
        name, n = base, 2
        while name in names:
            name, n = f"{base}-{n}", n + 1
        names.append(name)
    return names


def _step(n: int, draft: StepDraft, repos: Sequence[TaskRepo]) -> PlanStep:
    title = " ".join(draft.title.split())
    if not title or len(title) > MAX_STEP_TITLE:
        raise InvalidValue(f"step {n}: the title must be 1-{MAX_STEP_TITLE} characters")
    return PlanStep(
        n=n,
        title=title,
        description_md=_text(draft.description_md, MAX_TEXT, f"step {n} description"),
        acceptance_criteria=_items(draft.acceptance_criteria, f"step {n} criteria"),
        repo_path=_repo(draft.repo, repos, n),
        files=_items(draft.files, f"step {n} files", limit=MAX_FILES),
    )


def _repo(value: str, repos: Sequence[TaskRepo], n: int) -> str:
    value = value.strip().rstrip("/")
    if not value and len(repos) == 1:
        return repos[0].path
    for repo, folder in zip(repos, repo_folders(repos), strict=True):
        if value in (repo.path, repo.name, folder):
            return repo.path
    names = ", ".join(r.name for r in repos)
    raise InvalidValue(f"step {n}: {value or 'no repo'} isn't one of the task's repos ({names})")


def _text(value: str, limit: int, what: str) -> str:
    value = value.strip()
    if len(value) > limit:
        raise InvalidValue(f"{what} must be at most {limit} characters")
    return value


def _items(values: Sequence[str], what: str, *, limit: int = MAX_ITEMS) -> tuple[str, ...]:
    items = tuple(" ".join(v.split()) for v in values if v.strip())
    if len(items) > limit:
        raise InvalidValue(f"{what}: at most {limit}")
    if any(len(i) > MAX_ITEM for i in items):
        raise InvalidValue(f"{what}: each at most {MAX_ITEM} characters")
    return items


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(v) for v in value if isinstance(v, (str, int, float)))
