#!/usr/bin/env bash
# Fails if a migration that already exists on origin/main was modified or deleted.
# New migration files are fine. See specs/06-data-and-persistence.md.
set -euo pipefail

base="$(git merge-base HEAD origin/main 2>/dev/null || true)"
[ -z "$base" ] && exit 0

pattern=':(glob)backend/src/**/migrations/versions/*.py'
changed="$(git diff --name-only --diff-filter=MD "$base" -- "$pattern" || true)"
staged="$(git diff --cached --name-only --diff-filter=MD -- "$pattern" || true)"
all="$(printf '%s\n%s\n' "$changed" "$staged" | sed '/^$/d' | sort -u)"

if [ -n "$all" ]; then
  echo "These migrations are already on main and must not be edited or deleted:"
  echo "$all"
  echo "Create a new migration instead."
  exit 1
fi
