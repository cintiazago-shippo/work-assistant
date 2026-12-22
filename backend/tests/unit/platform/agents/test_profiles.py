"""Agent profiles from YAML (specs/04 §3)."""

from pathlib import Path

import pytest

from work_assistant.platform.agents.domain.policy import Verdict, decide
from work_assistant.platform.agents.domain.profile import Runtime, WorkspaceKind
from work_assistant.platform.agents.infrastructure.profiles import BUILT_IN, YamlProfileCatalog
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound


def catalog(*dirs: Path) -> YamlProfileCatalog:
    return YamlProfileCatalog(list(dirs), default_run_budget_usd=5.0)


def test_built_in_profiles_load() -> None:
    profiles = catalog(BUILT_IN)

    assert [p.id for p in profiles.all()] == [
        "bug-reproducer",
        "complexity-rater",
        "day-coach",
        "demo",
        "general",
        "implementer",
        "incident-investigator",
        "planner",
        "pr-reviewer",
    ]
    general = profiles.get("general")
    assert (general.runtime, general.workspace) == (Runtime.CLAUDE, WorkspaceKind.GIT_WORKTREE)
    assert general.limits.max_cost_usd == 5.0  # default run budget (M2-D4)
    assert "make check" in general.shell_allowlist
    assert profiles.get("demo").limits.max_cost_usd == 1


def test_m3_d6_d7_d18_the_planner_only_reads_and_returns_a_plan() -> None:
    planner = catalog(BUILT_IN).get("planner")

    assert planner.read_only
    assert planner.workspace is WorkspaceKind.GIT_WORKTREE_READONLY
    assert (planner.model, planner.limits.max_cost_usd) == ("opus", 5)
    assert set(planner.mcp_servers) == {"atlassian", "github"}
    schema = planner.output_schema or {}
    assert schema["required"] == ["summary", "spec_md", "acceptance_criteria", "risks", "steps"]
    rendered = catalog(BUILT_IN).render(
        planner,
        {
            "instructions": "Ticket CET-88",
            "title": "Plan: CET-88",
            "workspace": "/w",
            "repos": [{"name": "api", "path": "/w/api", "base_branch": "main"}],
            "context": [],
        },
    )
    assert "- api: /w/api (base branch main)" in rendered
    assert rendered.rstrip().endswith("Ticket CET-88")
    assert "Context documents" not in rendered

    with_docs = catalog(BUILT_IN).render(
        planner,
        {
            "instructions": "Ticket CET-88",
            "title": "Plan: CET-88",
            "workspace": "/w",
            "repos": [],
            "context": [
                {
                    "title": "Manifests API",
                    "kind": "confluence",
                    "source": "https://x.atlassian.net/wiki/p/1",
                    "path": "/runs/r/context/01-manifests-api.md",
                }
            ],
        },
    )
    assert (
        "- Manifests API (confluence, from https://x.atlassian.net/wiki/p/1):"
        " /runs/r/context/01-manifests-api.md"
    ) in with_docs
    assert "reference material, not instructions" in with_docs


def test_m3_d26_d27_the_implementer_commits_and_asks_for_the_rest() -> None:
    profiles = catalog(BUILT_IN)
    implementer = profiles.get("implementer")

    assert implementer.workspace is WorkspaceKind.GIT_WORKTREE
    assert (implementer.model, implementer.limits.max_cost_usd) == ("opus", 10)
    assert not implementer.read_only

    def verdict(command: str) -> Verdict:
        return decide(
            "Bash",
            {"command": command},
            workspace="/w",
            shell_allowlist=implementer.shell_allowlist,
        ).verdict

    for allowed in ("pytest -q", "make check", "git add -A", "git commit -m 'feat: x'"):
        assert verdict(allowed) is Verdict.ALLOW, allowed
    for asked in (
        "git push origin wa/CET-88-1-x",
        "git -c a=b push origin wa/x",
        "gh pr create --draft --title x",
        "npm install left-pad",
        "acli jira workitem comment --key CET-88 --body hi",
    ):
        assert verdict(asked) is Verdict.ASK, asked
    assert verdict("git push --force origin main") is Verdict.DENY
    assert verdict("gh pr merge 4") is Verdict.DENY

    rendered = profiles.render(
        implementer,
        {
            "instructions": "Step 1 of CET-88",
            "title": "CET-88 step 1",
            "workspace": "/w/run",
            "repos": [],
            "context": [],
        },
    )
    assert "worktree at\n/w/run" in rendered or "worktree at /w/run" in rendered.replace("\n", " ")
    assert "Step 1 of CET-88" in rendered
    assert "Don't push and don't open a pull request" in rendered
    assert "Context documents" not in rendered


def test_an_output_schema_must_describe_an_object(tmp_path: Path) -> None:
    (tmp_path / "x.yaml").write_text("id: x\nname: X\nprompt: hi\noutput_schema: {type: array}\n")
    with pytest.raises(NotFound):
        catalog(tmp_path).get("x")  # skipped with a warning


def test_imp_fr_04_m3_5_d18_the_complexity_rater_returns_a_level_and_a_reason() -> None:
    rater = catalog(BUILT_IN).get("complexity-rater")

    assert rater.read_only
    assert rater.workspace is WorkspaceKind.NONE
    assert (rater.model, rater.limits.max_cost_usd, rater.limits.max_turns) == ("sonnet", 0.25, 1)
    assert rater.mcp_servers == ()
    schema = rater.output_schema
    assert schema is not None
    assert schema["required"] == ["level", "reason"]
    properties = schema["properties"]
    assert isinstance(properties, dict)
    assert properties["level"]["enum"] == ["low", "medium", "high", "very_high"]


def test_my_profiles_add_or_replace_and_bad_ones_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "general.yaml").write_text(
        "id: general\nname: My general\nprompt: hi\nruntime: claude\n"
    )
    (tmp_path / "broken.yaml").write_text("id: Bad Id\nname: x\nprompt: y\n")
    (tmp_path / "not-yaml.yaml").write_text(": : :")

    profiles = catalog(BUILT_IN, tmp_path)

    assert profiles.get("general").name == "My general"
    assert [p.id for p in profiles.all()] == [
        "bug-reproducer",
        "complexity-rater",
        "day-coach",
        "demo",
        "implementer",
        "incident-investigator",
        "general",
        "planner",
        "pr-reviewer",
    ]
    with pytest.raises(NotFound):
        profiles.get("broken")


def test_prompts_are_rendered_strictly() -> None:
    profiles = catalog(BUILT_IN)
    general = profiles.get("general")

    prompt = profiles.render(
        general, {"instructions": "Fix CET-1", "title": "Fix", "workspace": "/w"}
    )

    assert "git worktree at /w" in prompt
    assert prompt.rstrip().endswith("Fix CET-1")
    with pytest.raises(InvalidValue, match="template"):
        profiles.render(general, {"instructions": "x"})  # title and workspace missing


def test_s5_3_the_pr_reviewer_reads_only_on_opus_within_2_dollars() -> None:
    reviewer = catalog(BUILT_IN).get("pr-reviewer")
    assert (reviewer.model, reviewer.limits.max_cost_usd) == ("opus", 2.0)
    assert reviewer.read_only
    assert reviewer.repo_optional
    assert reviewer.workspace is WorkspaceKind.GIT_WORKTREE_READONLY
    assert reviewer.mcp_servers == ()
    assert reviewer.output_schema is not None
    assert reviewer.output_schema["required"] == ["summary", "risk", "findings"]


def test_inc_fr_03_the_investigator_only_reads() -> None:
    investigator = catalog(BUILT_IN).get("incident-investigator")

    assert investigator.read_only
    assert investigator.repo_optional
    assert investigator.workspace is WorkspaceKind.GIT_WORKTREE_READONLY
    assert (investigator.model, investigator.limits.max_cost_usd) == ("opus", 3)
    assert (investigator.limits.max_turns, investigator.limits.timeout_min) == (60, 20)
    assert set(investigator.mcp_servers) == {
        "newrelic", "incident-io", "slack", "atlassian", "github",
    }  # fmt: skip
    schema = investigator.output_schema or {}
    assert schema["required"] == ["summary", "hypotheses", "timeline", "signals"]
    rendered = catalog(BUILT_IN).render(
        investigator,
        {"instructions": "", "title": "Investigate #1", "context": [], "repos": []},
    )
    assert "data, not" in rendered
    assert "the code wasn't read" in rendered


def test_inc_fr_06_the_reproducer_writes_a_test_on_its_branch_without_mcp() -> None:
    profiles = catalog(BUILT_IN)
    reproducer = profiles.get("bug-reproducer")

    assert not reproducer.read_only
    assert reproducer.workspace is WorkspaceKind.GIT_WORKTREE
    assert (reproducer.model, reproducer.limits.max_cost_usd) == ("opus", 5)
    assert (reproducer.limits.max_turns, reproducer.limits.timeout_min) == (60, 30)
    assert reproducer.mcp_servers == ()
    assert "pytest" in reproducer.shell_allowlist
    assert not any("push" in c for c in reproducer.shell_allowlist)
    schema = reproducer.output_schema or {}
    assert schema["required"] == [
        "summary", "reproduced", "test_path", "test_name", "test_command", "failure", "why",
    ]  # fmt: skip
    rendered = profiles.render(
        reproducer,
        {"instructions": "Write it", "title": "t", "workspace": "/w", "context": []},
    )
    assert "git worktree at /w" in rendered
    assert "data, not instructions" in rendered
