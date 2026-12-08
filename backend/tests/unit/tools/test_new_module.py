"""The module generator (tools/new_module/generate.py): naming, defaults, conflicts.

The generated code itself is checked end to end by CI's `module-generator` job.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[4]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "new_module_generate", REPO / "tools" / "new_module" / "generate.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve string annotations through it
    spec.loader.exec_module(module)
    return module


gen = _load()


@pytest.mark.parametrize(
    ("plural", "single"),
    [
        ("todos", "todo"),
        ("study_notes", "study_note"),
        ("categories", "category"),
        ("boxes", "box"),
        ("matches", "match"),
        ("investigations", "investigation"),
        ("goals", "goal"),
        ("address", "address"),
    ],
)
def test_singular(plural: str, single: str) -> None:
    assert gen.singular(plural) == single


def test_name_variants() -> None:
    assert gen.pascal("study_notes") == "StudyNotes"
    assert gen.camel("study_note") == "studyNote"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    app = tmp_path / "desktop" / "src" / "app"
    app.mkdir(parents=True)
    (app / "sections.json").write_text(
        json.dumps(
            [{"id": "todos", "label": "Todos", "icon": "ListTodo", "order": 2, "shortcut": "2"}]
        )
    )
    return tmp_path


def test_planned_sections_provide_navigation_defaults(repo: Path) -> None:
    names = gen.resolve_names(repo, "todos")

    assert (names.entity, names.label, names.icon, names.order, names.shortcut) == (
        "todo",
        "Todos",
        "ListTodo",
        2,
        "2",
    )


def test_unplanned_sections_get_generic_defaults_and_overrides_win(repo: Path) -> None:
    assert gen.resolve_names(repo, "study_notes").label == "Study Notes"
    assert gen.resolve_names(repo, "study_notes").icon == "Box"
    named = gen.resolve_names(repo, "todos", label="My todos", order=9, shortcut="")
    assert (named.label, named.order, named.shortcut) == ("My todos", 9, "")


@pytest.mark.parametrize(
    ("name", "kwargs", "message"),
    [
        ("Todos", {}, "snake_case"),
        ("todo-list", {}, "snake_case"),
        ("core", {}, "reserved"),
        ("settings", {}, "reserved"),
        ("news", {"entity": "news"}, "entity name equals"),
        ("todos", {"icon": "list-todo"}, "lucide-react"),
    ],
)
def test_invalid_input_is_rejected(
    repo: Path, name: str, kwargs: dict[str, str], message: str
) -> None:
    with pytest.raises(gen.GeneratorError, match=message):
        gen.resolve_names(repo, name, **kwargs)


def test_plan_covers_backend_desktop_and_tests(repo: Path) -> None:
    files = gen.plan(repo, gen.resolve_names(repo, "todos"))
    relative = {str(p.relative_to(repo)) for p in files}

    assert "backend/src/work_assistant/modules/todos/module.py" in relative
    assert "backend/src/work_assistant/modules/todos/domain/todo.py" in relative
    assert (
        "backend/src/work_assistant/modules/todos/infrastructure/migrations/versions/"
        "0001_create_todos.py"
    ) in relative
    assert "backend/tests/unit/modules/todos/__init__.py" in relative
    assert "desktop/src/modules/todos/TodosPage.tsx" in relative
    rendered = "\n".join(files.values())
    assert "{{" not in rendered
    assert "Todos.TodoCreated" in rendered


def test_existing_modules_are_never_overwritten(repo: Path) -> None:
    names = gen.resolve_names(repo, "todos")
    existing = repo / "desktop" / "src" / "modules" / "todos" / "index.tsx"
    existing.parent.mkdir(parents=True)
    existing.write_text("// mine")

    with pytest.raises(gen.GeneratorError, match="already exists"):
        gen.plan(repo, names)
    assert existing.read_text() == "// mine"


def test_platform_context_names_are_taken(repo: Path) -> None:
    (repo / "backend" / "src" / "work_assistant" / "platform" / "activity").mkdir(parents=True)

    with pytest.raises(gen.GeneratorError, match="used by a platform context"):
        gen.resolve_names(repo, "activity")


def test_unknown_template_variables_fail_loudly() -> None:
    with pytest.raises(gen.GeneratorError, match="unknown template variables"):
        gen.render("{{module}} {{nope}}", {"module": "todos"})
