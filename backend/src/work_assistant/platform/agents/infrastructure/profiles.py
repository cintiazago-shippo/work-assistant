"""Agent profiles from YAML (specs/04 §3): built-in ones ship with the app, mine in
``~/.work-assistant/agents/*.yaml`` add to or replace them (same id wins)."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import structlog
import yaml
from jinja2 import StrictUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment

from work_assistant.platform.agents.domain.profile import (
    AgentProfile,
    RunLimits,
    Runtime,
    WorkspaceKind,
    tuple_of_str,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound

log = structlog.get_logger(__name__)

BUILT_IN = Path(__file__).resolve().parent.parent / "profiles"


def parse_profile(data: Mapping[str, Any], *, default_run_budget_usd: float) -> AgentProfile:
    limits = dict(data.get("limits") or {})
    limits.setdefault("max_cost_usd", default_run_budget_usd)
    script = data.get("script") or ()
    schema = data.get("output_schema")
    if schema is not None and not isinstance(schema, Mapping):
        raise InvalidValue("output_schema must be a mapping (a JSON Schema object)")
    if not isinstance(script, Sequence) or not all(isinstance(s, Mapping) for s in script):
        raise InvalidValue("script must be a list of steps")
    try:
        return AgentProfile(
            id=str(data["id"]),
            name=str(data["name"]),
            description=str(data.get("description", "")),
            runtime=Runtime(data.get("runtime", "claude")),
            prompt=str(data["prompt"]),
            workspace=WorkspaceKind(data.get("workspace", "none")),
            allowed_tools=tuple_of_str(data.get("allowed_tools"), "allowed_tools"),
            shell_allowlist=tuple_of_str(data.get("shell_allowlist"), "shell_allowlist"),
            mcp_servers=tuple_of_str(data.get("mcp_servers"), "mcp_servers"),
            limits=RunLimits(**limits),
            model=data.get("model"),
            script=tuple(script),
            output_schema=dict(schema) if schema is not None else None,
            read_only=bool(data.get("read_only", False)),
            repo_optional=bool(data.get("repo_optional", False)),
        )
    except KeyError as missing:
        raise InvalidValue(f"profile is missing {missing}") from None
    except (TypeError, ValueError) as error:
        raise InvalidValue(f"invalid profile: {error}") from None


class YamlProfileCatalog:
    """Implements ``ProfileCatalog``. Invalid files are skipped with a warning."""

    def __init__(self, directories: Sequence[Path], *, default_run_budget_usd: float) -> None:
        self._profiles: dict[str, AgentProfile] = {}
        for directory in directories:
            for path in sorted(directory.glob("*.yaml")) if directory.is_dir() else []:
                try:
                    data = yaml.safe_load(path.read_text(encoding="utf-8"))
                    if not isinstance(data, Mapping):
                        raise InvalidValue("not a mapping")
                    profile = parse_profile(data, default_run_budget_usd=default_run_budget_usd)
                except (InvalidValue, yaml.YAMLError) as error:
                    log.warning("agents.profile_skipped", path=str(path), error=str(error))
                    continue
                self._profiles[profile.id] = profile
        self._templates = SandboxedEnvironment(undefined=StrictUndefined, autoescape=False)

    def all(self) -> list[AgentProfile]:
        return sorted(self._profiles.values(), key=lambda p: p.name.lower())

    def get(self, profile_id: str) -> AgentProfile:
        try:
            return self._profiles[profile_id]
        except KeyError:
            raise NotFound(f"agent profile {profile_id!r} not found") from None

    def render(self, profile: AgentProfile, variables: Mapping[str, object]) -> str:
        try:
            return self._templates.from_string(profile.prompt).render(**variables)
        except TemplateError as error:
            raise InvalidValue(f"profile {profile.id}: prompt template error: {error}") from None
