# 06 — Data & Persistence

Status: Draft

## Database
- PostgreSQL 16, extensions: `pgvector`, `pg_trgm`, `citext`.
- One database `work_assistant`; **one schema per module/platform context**:
  `todos, tasks, incidents, reviews, study, performance, agents, integrations, activity, core`.
- `core` holds the outbox, settings, and job queue tables (procrastinate).
- No cross-schema foreign keys; cross-module references are stored as `WorkItemRef`
  (module, type, id) and resolved through facades.

## Persistence rules
- Repositories live in `infrastructure`, return domain aggregates, one repository per aggregate.
- Unit of Work wraps a transaction; domain events are written to `core.outbox` in the same
  transaction; a dispatcher publishes them after commit (at-least-once; handlers idempotent).
- Read models for dashboards/lists can use SQL views or dedicated query services
  (no aggregate hydration needed).
- Optimistic locking via `version` column.
- Soft delete only where undo matters (todos, notes); otherwise hard delete.

## Migrations
- Alembic with separate version tables per schema (`<schema>.alembic_version`),
  so modules evolve independently. `just migrate` runs all in dependency order.
- Backend runs pending migrations on startup (with a backup prompt before destructive ones).

## Search
- Full-text: `tsvector` generated columns on titles/descriptions per module;
  `SearchProvider`s are federated by `/search`.
- Semantic: `vector(1536)` (dimension configurable) on study sources/notes and
  investigation summaries; HNSW index.

## Local Postgres provisioning
- **Dev**: `docker-compose.yml` with `pgvector/pgvector:pg16`.
- **App first run** wizard: detect `DATABASE_URL` / local Postgres on 5432 /
  Docker → offer to start a container. See ADR-0003. P1: bundled Postgres.

## Backup & retention
- Daily `pg_dump` to `~/.work-assistant/backups` (keep 14). Export/Import in Settings.
- Agent run events older than 90 days are compacted (keep summary + outcomes).
