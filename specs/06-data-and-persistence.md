# 06 — Data & Persistence

Status: Draft

## Database
- PostgreSQL 16, extensions: `pgvector`, `pg_trgm`, `citext`.
- One database `work_assistant`; **one schema per module/platform context**:
  `todos, tasks, incidents, reviews, study, performance, impact, agents, integrations, activity, core`.
  `impact` (S3.5.1): `deliveries` (unique source + external id, indexed by merge time; S3.5.2:
  tickets too — `merged_at` holds the resolution time — and a PR's `head_ref`, `jira_keys`;
  S3.5.3: the rating columns `ai_level`, `rating_reason`, `rating_model`, `rated_at`,
  `my_level`, `my_level_at`, `rating_run_id` (indexed), `rating_run_auto`, `rating_run_at`,
  `rating_cost_usd`, `rating_error`; S3.5.4: `pinned`, `hidden`, `note`), `impact.settings` (one row:
  `presenter_name`) and `impact.whats_next` (`first_day`, `last_day`, `text`; S3.5.5),
  `reviews` (unique external id, indexed by my first review), `import_runs` (one row).
- `core` holds the outbox, settings, and job queue tables (procrastinate).
- No cross-schema foreign keys; cross-module references are stored as `WorkItemRef`
  (module, type, id) and resolved through facades.

## Persistence rules
- Repositories live in `infrastructure`, return domain aggregates, one repository per aggregate.
- Unit of Work wraps a transaction; domain events are written to `core.outbox` in the same
  transaction; a dispatcher publishes them after commit (at-least-once; handlers idempotent).
  The dispatcher loop is woken by a notify after each commit and otherwise polls. It clears
  the wakeup flag *before* dispatching a batch, so a notify that arrives mid-batch triggers
  another pass right away instead of waiting a full poll interval (fixed in S2.7).
- Read models for dashboards/lists can use SQL views or dedicated query services
  (no aggregate hydration needed).
- Optimistic locking via `version` column.
- Soft delete only where undo matters (todos, notes); otherwise hard delete.

## Migrations
- Alembic with separate version tables per schema (`<schema>.alembic_version`),
  so modules evolve independently. Each owner keeps its history next to its code in
  `<owner>/infrastructure/migrations/` (e.g. `shared_kernel/infrastructure/migrations/` for
  `core`), so adding a module needs no edits elsewhere. Revision ids are sequential per
  schema (`0001`, `0002`, ...).
- `make migrate` applies all (core first); `make migration schema=<s> m="..."` autogenerates
  one. A test fails if table definitions and migrations drift apart.
- Backend runs pending migrations on startup (with a backup prompt before destructive ones).

## Search
- Full-text: `tsvector` generated columns on titles/descriptions per module;
  `SearchProvider`s are federated by `/search`.
- Semantic: `vector(1536)` (dimension configurable) on study sources/notes and
  investigation summaries; HNSW index.

## Local Postgres provisioning
- **Dev**: `docker-compose.yml` with `pgvector/pgvector:pg16`.
- **Packaged app** (decision D4): Electron main checks Docker is running, then starts (or
  creates) the `work-assistant-db` container with a named volume `work_assistant_pgdata`,
  bound to `127.0.0.1` only. If Docker is not running, a blocking screen explains how to
  start it. `DATABASE_URL` can override this. See ADR-0003.

## Backup & retention
- Daily `pg_dump` to `~/.work-assistant/backups` (keep 14). Export/Import in Settings.
- Agent run events older than 90 days are compacted (keep summary + outcomes).
