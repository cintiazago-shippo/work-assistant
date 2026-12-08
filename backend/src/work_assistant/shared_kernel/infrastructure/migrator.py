"""Per-schema Alembic migrations (specs/06-data-and-persistence.md §Migrations).

Every schema owner (``core`` and each module) keeps an Alembic script directory next to
its code, e.g. ``modules/todos/infrastructure/migrations/``, with its own version table
``<schema>.alembic_version``. Schemas therefore evolve independently, and adding a
module needs no edits elsewhere.

The ``env.py`` in each directory is two lines: it calls ``run_alembic_env()``.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from alembic import command, context
from alembic.config import Config
from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class MigrationSource:
    schema: str
    script_location: Path
    metadata: MetaData | None = field(default=None, compare=False)


def _config(url: str, source: MigrationSource) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(source.script_location))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.set_main_option("path_separator", "os")
    cfg.attributes["schema"] = source.schema
    cfg.attributes["metadata"] = source.metadata
    return cfg


def upgrade_all(url: str, sources: list[MigrationSource]) -> None:
    """Upgrade every schema to head, in the given order (core first)."""
    for source in sources:
        command.upgrade(_config(url, source), "head")


def create_revision(url: str, source: MigrationSource, message: str) -> None:
    """Autogenerate a new revision for one schema (used by ``make migration``).

    Revision ids are sequential per schema (``0001``, ``0002`` ...) so history reads in order.
    """
    versions = source.script_location / "versions"
    next_id = f"{len(list(versions.glob('[0-9][0-9][0-9][0-9]_*.py'))) + 1:04d}"
    command.revision(_config(url, source), message=message, autogenerate=True, rev_id=next_id)


def run_alembic_env() -> None:
    """Body of every ``env.py``. Online mode only: the app always has a database."""
    if context.is_offline_mode():
        raise RuntimeError("offline migrations are not supported")

    cfg = context.config
    schema: str = cfg.attributes["schema"]
    metadata: MetaData | None = cfg.attributes.get("metadata")
    url = cfg.get_main_option("sqlalchemy.url")
    if url is None:
        raise RuntimeError("sqlalchemy.url is not set")

    engine = create_engine(url)
    with engine.connect() as connection:
        _run(connection, schema, metadata)
    engine.dispose()


def include_name_for(schema: str) -> Callable[[str | None, str, object], bool]:
    """Autogenerate filter: only this owner's schema, never Alembic's own version table."""

    def include_name(name: str | None, type_: str, _parent: object) -> bool:
        if type_ == "schema":
            return name == schema
        if type_ == "table":
            # Alembic's own table and procrastinate's tables (created from vendored SQL,
            # not from our metadata) are not compared.
            return name != "alembic_version" and not (name or "").startswith("procrastinate_")
        return True

    return include_name


def _run(connection: Connection, schema: str, metadata: MetaData | None) -> None:
    connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    connection.commit()

    context.configure(
        connection=connection,
        target_metadata=metadata,
        version_table_schema=schema,
        include_schemas=True,
        include_name=include_name_for(schema),
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def core_migration_source() -> MigrationSource:
    # Imported here: the outbox module imports SQLAlchemy models; keep this module light.
    from work_assistant.shared_kernel.infrastructure.outbox import core_metadata  # noqa: PLC0415

    return MigrationSource("core", Path(__file__).parent / "migrations", core_metadata)
