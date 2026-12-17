import textwrap
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from tests.conftest import TEST_TOKEN
from tests.support.modules.bookmarks.domain.bookmark import BookmarkSaved
from work_assistant.app.bootstrap import bootstrap
from work_assistant.app.main import create_app
from work_assistant.app.module_registry import ModuleLoadError
from work_assistant.app.settings import Settings
from work_assistant.platform.activity.api import ACTIVITY_QUERIES

EXAMPLE = "tests.support.modules"


def settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "session_token": SecretStr(TEST_TOKEN),
        "database_url": None,
        "log_json": False,
        "timezone": "America/Sao_Paulo",
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_bootstrap_registers_events_and_handlers_of_enabled_modules() -> None:
    application = bootstrap(settings(), EXAMPLE)

    assert [m.module.name for m in application.modules] == [
        "activity",
        "agents",
        "integrations",
        "mcp_server",
        "bookmarks",
    ]
    tools = application.core.mcp_tools()
    assert tools.get("activity_log") is not None  # platform tools; no table, no migrations
    assert application.core.event_registry().is_registered(BookmarkSaved.event_type)
    assert [s.schema for s in application.migration_sources()] == [
        "core",
        "activity",
        "agents",
        "integrations",
        "bookmarks",
    ]


def test_disabled_modules_are_not_wired_but_still_migrated() -> None:
    application = bootstrap(settings(enabled_modules=[]), EXAMPLE)

    # Platform contexts are always on; enabled_modules only selects feature modules.
    assert [m.module.name for m in application.modules] == [
        "activity",
        "agents",
        "integrations",
        "mcp_server",
    ]
    assert not application.core.event_registry().is_registered(BookmarkSaved.event_type)
    assert [s.schema for s in application.migration_sources()] == [
        "core",
        "activity",
        "agents",
        "integrations",
        "bookmarks",
    ]


def test_module_facades_are_registered() -> None:
    application = bootstrap(settings(), EXAMPLE)

    facade = application.core.facades().get(ACTIVITY_QUERIES)
    assert callable(facade.count_by_kind)


def test_module_routes_are_mounted_under_their_name() -> None:
    app = create_app(settings(), EXAMPLE)

    paths = set(app.openapi()["paths"])  # what clients (and the generated TS client) see
    assert "/api/v1/bookmarks" in paths
    assert "/api/v1/bookmarks/{bookmark_id}" in paths


def test_clock_uses_the_configured_timezone() -> None:
    application = bootstrap(settings(timezone="Asia/Tokyo"), EXAMPLE)

    assert str(application.core.clock().user_timezone()) == "Asia/Tokyo"


def test_module_jobs_are_registered() -> None:
    application = bootstrap(settings(), EXAMPLE)

    assert application.core.job_queue().job_names == [
        "bookmarks.daily_digest",
        "bookmarks.verify_link",
        "integrations.check_connection",
    ]


def test_jobs_must_be_named_after_their_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "badjobs" / "sloppy").mkdir(parents=True)
    (tmp_path / "badjobs" / "__init__.py").write_text("")
    (tmp_path / "badjobs" / "sloppy" / "__init__.py").write_text("")
    (tmp_path / "badjobs" / "sloppy" / "module.py").write_text(
        textwrap.dedent(
            """
            from dependency_injector import containers
            from work_assistant.shared_kernel.module import JobDefinition, Module

            class C(containers.DeclarativeContainer):
                pass

            async def run() -> None:
                pass

            class M(Module[C]):
                name = "sloppy"

                def create_container(self, core):
                    return C()

                def jobs(self, container):
                    return [JobDefinition("other.run", run)]

            MODULE = M()
            """
        )
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(ModuleLoadError, match=r"must start with 'sloppy\.'"):
        bootstrap(settings(), "badjobs")


def test_s4_4_the_clock_offset_needs_the_test_env() -> None:
    plain = bootstrap(settings(test_now_offset=24), EXAMPLE)
    assert plain.core.clock().now() - datetime.now(UTC) < timedelta(minutes=1)
    moved = bootstrap(settings(test_now_offset=24, env="test"), EXAMPLE)
    assert moved.core.clock().now() - datetime.now(UTC) > timedelta(hours=23)
