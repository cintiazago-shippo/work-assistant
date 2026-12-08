# ADR-0003: Local PostgreSQL provisioning

- Status: Proposed
- Date: 2026-12-08

## Context
Postgres is required (requested stack, pgvector for semantic search, robust job queue).
A desktop app must still be easy to start.

## Decision
- Phase 1 (MVP): the app connects to a Postgres given by `DATABASE_URL`; first-run wizard
  detects a local server or offers to start the `pgvector/pgvector:pg16` Docker container.
- Phase 2 (P1): bundle Postgres binaries and let Electron main manage a private cluster in
  `~/.work-assistant/pgdata` (init, start, stop, upgrade).

## Consequences
+ Fast to deliver; developers already run Docker.
− Phase 1 requires Docker or a local Postgres; acceptable for the primary (engineer) user.
