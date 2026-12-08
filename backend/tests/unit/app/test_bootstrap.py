from pydantic import SecretStr

from tests.conftest import TEST_TOKEN
from tests.support.modules.bookmarks.domain.bookmark import BookmarkSaved
from work_assistant.app.bootstrap import bootstrap
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings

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

    assert [m.module.name for m in application.modules] == ["bookmarks"]
    assert application.core.event_registry().is_registered(BookmarkSaved.event_type)
    assert [s.schema for s in application.migration_sources()] == ["core", "bookmarks"]


def test_disabled_modules_are_not_wired_but_still_migrated() -> None:
    application = bootstrap(settings(enabled_modules=[]), EXAMPLE)

    assert application.modules == []
    assert not application.core.event_registry().is_registered(BookmarkSaved.event_type)
    assert [s.schema for s in application.migration_sources()] == ["core", "bookmarks"]


def test_module_routes_are_mounted_under_their_name() -> None:
    app = create_app(settings(), EXAMPLE)

    paths = set(app.openapi()["paths"])  # what clients (and the generated TS client) see
    assert "/api/v1/bookmarks" in paths
    assert "/api/v1/bookmarks/{bookmark_id}" in paths


def test_clock_uses_the_configured_timezone() -> None:
    application = bootstrap(settings(timezone="Asia/Tokyo"), EXAMPLE)

    assert str(application.core.clock().user_timezone()) == "Asia/Tokyo"
