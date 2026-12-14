# CLAUDE.md — Work Assistant

Desktop app (Electron + React) with a Python FastAPI sidecar and PostgreSQL.
**Specs in `specs/` are the source of truth.** Read the relevant spec before coding.

## Where things are
- `specs/README.md` — index. Architecture: `specs/01-architecture.md`. Domain: `specs/03-domain-model.md`.
- Feature specs: `specs/features/F*.md` (requirement IDs like `TSK-FR-04`).
- `backend/src/work_assistant/{app,shared_kernel,platform,modules/<name>}`
- `desktop/{electron,src/{app,shared,modules/<name>}}`

## Workflow (see specs/10-ai-driven-development.md)
1. Confirm the spec + requirement IDs for the slice.
2. Write a plan in `docs/plans/` and wait for approval.
3. Tests first for domain & use cases; implement one vertical slice.
4. Run `make check` before proposing a PR. Reference requirement IDs in the PR.
5. Keep specs current: every decision the spec didn't cover goes into the relevant spec in the
   same PR (list it under "Decisions not in the spec" with where it was recorded).
6. When a milestone's last slice is merged, close it with the `finish-milestone` skill: update
   the root `README.md` and every sub README (`backend/`, `desktop/`, `specs/`, …) to what the
   app does now, mark the milestone done in `specs/12-roadmap.md` and its plan.

## Architecture rules (enforced by import-linter — do not bypass)
- Layers: `interface → application → domain`; `infrastructure` implements application ports.
- `domain` is pure Python: no FastAPI, SQLAlchemy, Pydantic settings, httpx, MCP, LLM SDKs.
- Modules never import other modules' internals: use events or `<module>/api.py` facades.
- Each module owns its DB schema; no cross-schema joins or FKs.
- Wiring only in `app/bootstrap.py`. New module: `make new-module name=<name>`.
- LLM/agent access only via `AgentRunnerPort` / `LlmPort`.
- Frontend modules import only from `src/shared` and themselves.

## Conventions
- Python: ruff, mypy strict, async SQLAlchemy 2.0, UUIDv7 ids, UTC timestamps.
- TS: strict, TanStack Query for server state, Zustand for UI state, shadcn/ui components.
- API changes → `make gen-api` and commit the generated client.
- Conventional Commits. Never commit secrets. Never edit merged migrations.
