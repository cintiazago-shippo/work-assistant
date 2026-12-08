import pytest

from work_assistant.app.migrate_cli import main, migration_sources


def test_core_is_migrated_first() -> None:
    assert migration_sources()[0].schema == "core"


def test_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WA_DATABASE_URL", raising=False)

    assert main(["upgrade"]) == 2


def test_rejects_unknown_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_DATABASE_URL", "postgresql+psycopg://x@127.0.0.1:1/none")

    assert main(["revision", "--schema", "nope", "-m", "x"]) == 2
