"""Scaffold a new module (backend + desktop) from templates/.

    make new-module name=todos [entity=todo] [label="Todos"] [icon=ListTodo] [order=2] [shortcut=2]

Defaults for label/icon/order/shortcut come from desktop/src/app/sections.json when the
section is planned there. The generated module passes `make check` as is; then adapt it to
the feature spec (see .claude/skills/new-module/SKILL.md).

Standard library only, so it runs with any Python 3.12+.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

TEMPLATES = Path(__file__).parent / "templates"
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
RESERVED = {"core", "public", "settings", "system", "events", "health", "app", "shared"}
ICON_NAME = re.compile(r"^[A-Z][A-Za-z0-9]*$")


class GeneratorError(Exception):
    pass


def pascal(snake: str) -> str:
    return "".join(part.capitalize() for part in snake.split("_"))


def camel(snake: str) -> str:
    p = pascal(snake)
    return p[0].lower() + p[1:]


def singular(name: str) -> str:
    """Naive English singular of the last word (override with entity=...)."""
    head, _, last = name.rpartition("_")
    if last.endswith("ies") and len(last) > 3:
        last = last[:-3] + "y"
    elif last.endswith(("ses", "xes", "ches", "shes")):
        last = last[:-2]
    elif last.endswith("s") and not last.endswith("ss"):
        last = last[:-1]
    return f"{head}_{last}" if head else last


@dataclass(frozen=True)
class Names:
    module: str
    entity: str
    label: str
    icon: str
    order: int
    shortcut: str | None

    def variables(self) -> dict[str, str]:
        return {
            "module": self.module,
            "Module": pascal(self.module),
            "entity": self.entity,
            "Entity": pascal(self.entity),
            "entity_camel": camel(self.entity),
            "entity_label": self.entity.replace("_", " "),
            "label": self.label,
            "label_lower": self.label.lower(),
            "icon": self.icon,
            "order": str(self.order),
            "shortcut_field": f", shortcut: '{self.shortcut}'" if self.shortcut else "",
            "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        }


def resolve_names(
    root: Path,
    module: str,
    *,
    entity: str | None = None,
    label: str | None = None,
    icon: str | None = None,
    order: int | None = None,
    shortcut: str | None = None,
) -> Names:
    if not SNAKE.match(module):
        raise GeneratorError(f"name {module!r} must be snake_case, e.g. todos or study_notes")
    if module in RESERVED:
        raise GeneratorError(f"name {module!r} is reserved")
    if (root / "backend" / "src" / "work_assistant" / "platform" / module).is_dir():
        raise GeneratorError(f"name {module!r} is already used by a platform context")
    entity = entity or singular(module)
    if not SNAKE.match(entity):
        raise GeneratorError(f"entity {entity!r} must be snake_case")
    if entity == module:
        raise GeneratorError(
            f"entity name equals the module name {module!r}: pass entity=<singular name>"
        )

    planned = _planned_section(root, module)
    names = Names(
        module=module,
        entity=entity,
        label=label or planned.get("label") or module.replace("_", " ").title(),
        icon=icon or planned.get("icon") or "Box",
        order=order if order is not None else int(planned.get("order", 50)),
        shortcut=shortcut if shortcut is not None else planned.get("shortcut"),
    )
    if not ICON_NAME.match(names.icon):
        raise GeneratorError(f"icon {names.icon!r} must be a lucide-react icon name, e.g. ListTodo")
    return names


def _planned_section(root: Path, module: str) -> dict[str, str]:
    sections_file = root / "desktop" / "src" / "app" / "sections.json"
    if not sections_file.exists():
        return {}
    for section in json.loads(sections_file.read_text()):
        if section.get("id") == module:
            return {k: v for k, v in section.items() if isinstance(v, str | int)}
    return {}


def render(text: str, variables: dict[str, str]) -> str:
    for key, value in variables.items():
        text = text.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[a-zA-Z_]+\}\}", text)
    if leftover:
        raise GeneratorError(f"unknown template variables: {sorted(set(leftover))}")
    return text


def target_path(template: Path, names: Names, variables: dict[str, str]) -> Path:
    relative = str(template.relative_to(TEMPLATES))
    relative = relative.replace("__module__", names.module).replace("__entity__", names.entity)
    return Path(render(relative, variables))


def plan(root: Path, names: Names) -> dict[Path, str]:
    """Every file to create (absolute path -> content). Fails if any already exists."""
    variables = names.variables()
    files: dict[Path, str] = {}
    for template in sorted(p for p in TEMPLATES.rglob("*") if p.is_file()):
        if "__pycache__" in template.parts:
            continue
        files[root / target_path(template, names, variables)] = render(
            template.read_text(), variables
        )
    # Test packages need __init__.py files (pytest uses package-relative names).
    for test_dir in {p.parent for p in files if "tests" in p.parts and p.suffix == ".py"}:
        for directory in [test_dir, *test_dir.parents]:
            if directory == root / "backend" / "tests":
                break
            init = directory / "__init__.py"
            if not init.exists():
                files.setdefault(init, "")

    existing = [p for p in files if p.exists() and p.name != "__init__.py"]
    if existing:
        shown = "\n  ".join(str(p.relative_to(root)) for p in existing[:5])
        raise GeneratorError(f"module {names.module!r} already exists:\n  {shown}")
    return files


def write(files: dict[Path, str]) -> None:
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def format_generated(root: Path, files: dict[Path, str]) -> None:
    backend = [str(p.relative_to(root / "backend")) for p in files if p.suffix == ".py"]
    desktop = [str(p.relative_to(root / "desktop")) for p in files if p.suffix in {".ts", ".tsx"}]
    if backend:
        _run(["uv", "run", "ruff", "check", "--fix", "-q", *backend], root / "backend")
        _run(["uv", "run", "ruff", "format", "-q", *backend], root / "backend")
    if desktop:
        _run(["npx", "prettier", "--write", "--log-level", "warn", *desktop], root / "desktop")


def _run(cmd: list[str], cwd: Path) -> None:
    result = subprocess.run(cmd, cwd=cwd, check=False)  # noqa: S603
    if result.returncode != 0:
        raise GeneratorError(f"command failed in {cwd.name}: {' '.join(cmd)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="new-module", description=__doc__.split("\n")[0])
    parser.add_argument("name", help="module name, snake_case and plural, e.g. todos")
    parser.add_argument("--entity", help="aggregate name, snake_case singular (default: guessed)")
    parser.add_argument("--label", help="navigation label (default: sections.json or Title Case)")
    parser.add_argument("--icon", help="lucide-react icon (default: sections.json or Box)")
    parser.add_argument("--order", type=int, help="position in the sidebar")
    parser.add_argument("--shortcut", help="Cmd/Ctrl + this key opens the section")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--no-format", action="store_true", help="skip ruff/prettier")
    parser.add_argument("--no-gen-api", action="store_true", help="skip make gen-api")
    args = parser.parse_args(argv)

    try:
        names = resolve_names(
            args.root,
            args.name,
            entity=args.entity,
            label=args.label,
            icon=args.icon,
            order=args.order,
            shortcut=args.shortcut,
        )
        files = plan(args.root, names)
        write(files)
        if not args.no_format:
            format_generated(args.root, files)
        if not args.no_gen_api:
            _run(["make", "--no-print-directory", "gen-api"], args.root)
    except GeneratorError as error:
        print(f"new-module: {error}", file=sys.stderr)
        return 1

    print(f"Created module {names.module!r} (entity {names.entity!r}, label {names.label!r}):")
    for path in sorted(files):
        print(f"  {path.relative_to(args.root)}")
    print(
        "\nNext: adapt the domain to the feature spec (tests first), then `make check`.\n"
        "Guide: .claude/skills/new-module/SKILL.md"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
