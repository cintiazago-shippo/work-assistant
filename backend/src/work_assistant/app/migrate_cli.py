"""``work-assistant-migrate``: apply or create per-schema migrations.

    work-assistant-migrate upgrade
    work-assistant-migrate revision --schema core -m "add settings table"

The database comes from ``WA_DATABASE_URL``.
"""

import argparse
import os
import sys
from collections.abc import Sequence

from work_assistant.app.bootstrap import migration_sources_for
from work_assistant.app.module_registry import discover_installed
from work_assistant.shared_kernel.infrastructure.migrator import (
    MigrationSource,
    create_revision,
    upgrade_all,
)


def migration_sources() -> list[MigrationSource]:
    """Core first, then every installed module."""
    platform, features = discover_installed()
    return migration_sources_for(platform + features)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="work-assistant-migrate")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("upgrade", help="upgrade every schema to head")
    rev = sub.add_parser("revision", help="autogenerate a migration for one schema")
    rev.add_argument("--schema", required=True)
    rev.add_argument("-m", "--message", required=True)
    args = parser.parse_args(argv)

    url = os.environ.get("WA_DATABASE_URL")
    if not url:
        print("WA_DATABASE_URL is not set", file=sys.stderr)
        return 2

    sources = migration_sources()
    if args.command == "upgrade":
        upgrade_all(url, sources)
        return 0

    by_schema = {s.schema: s for s in sources}
    if args.schema not in by_schema:
        print(f"unknown schema {args.schema!r}; known: {', '.join(by_schema)}", file=sys.stderr)
        return 2
    create_revision(url, by_schema[args.schema], args.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
