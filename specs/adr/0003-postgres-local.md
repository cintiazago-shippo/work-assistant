# ADR-0003: Local PostgreSQL via Docker

- Status: Accepted
- Date: 2026-12-08

## Context
Postgres is required (requested stack, pgvector for semantic search, robust job queue).
A desktop app must still be easy to start. The user already runs Docker (decision D4).

## Decision
- Postgres runs in Docker (`pgvector/pgvector:pg16`) for development and for the packaged app.
- On launch, Electron main checks Docker, then starts or creates the `work-assistant-db`
  container (named volume `work_assistant_pgdata`, port bound to `127.0.0.1`).
- `DATABASE_URL` overrides this for anyone who prefers their own server.
- No bundled Postgres binaries.

## Consequences
+ Simple to build and maintain; same database in dev and in the app.
− The app needs Docker running; a clear blocking screen handles the case where it isn't.
