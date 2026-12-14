# Plan — M0 Foundation

Status: **Done** (2026-12-08, last PR #14) · Milestone: M0 (specs/12-roadmap.md)

Goal: an app that opens on macOS, starts its Docker Postgres and Python backend, and
shows an empty shell with navigation. CI is green, and the architecture rules are enforced
from the first commit.

## Decisions taken for M0 (2026-12-08)
| Topic | Decision |
|-------|----------|
| Git flow | Claude pushes branches and opens **draft PRs**; one PR per slice; Cintia reviews and merges |
| Node package manager | **npm** |
| Task runner | **make** |
| Python | **3.13** (managed by uv) |
| Frontend lint/format | **ESLint + Prettier** (+ `eslint-plugin-boundaries`) |
| Build targets | **macOS Intel + Apple Silicon**: one DMG per architecture (S0.11: the frozen backend is a native binary per arch); ad-hoc signed, not notarized (no Apple Developer account); **built locally** with `make package` (release workflow deferred) |
| Backend DI | **dependency-injector**, wired only in `app/bootstrap.py` |
| Week start | **Monday** (weekly goals and reports) |
| App name | **Work Assistant** |
| macOS bundle id | **com.cintiazago.workassistant** |
| Dev ports | Postgres 54330, Vite 51730, standalone backend 58765 (uncommon, to avoid clashing with other projects); override in `.env`, check with `make ports` |
| Session token | Passed in `WA_SESSION_TOKEN` env var, not on the command line |
| Managed database | Container `work-assistant-db` on `127.0.0.1:54329`, volume `work_assistant_pgdata`; password generated once, stored encrypted with the OS keychain (S0.8) |
| TypeScript | 6.0.x (typescript-eslint does not support 7 yet) (S0.8) |

## Slices (one PR each, in order)

| # | Slice | Contents | Done when |
|---|-------|----------|-----------|
| S0.1 | Repo tooling | `Makefile` (`dev`, `check`, `test`, `lint`, `gen-api`, `new-module`, `db-up`), `docker-compose.yml` (pgvector pg16 on 127.0.0.1), `.editorconfig`, `.pre-commit-config.yaml` (ruff, eslint, prettier, gitleaks), PR template with requirement IDs, CI skeleton, spec updates for the decisions above | `make db-up` starts Postgres; CI runs |
| S0.2 | Backend skeleton | `backend/` uv project (Python 3.13), FastAPI app factory, `pydantic-settings`, structlog, `GET /api/v1/health`, token auth middleware, CLI entry `work-assistant-server --port --token`, ruff + mypy strict, pytest | `make test` green; server starts and answers health with token |
| S0.3 | Shared kernel | `Entity`, `AggregateRoot`, `ValueObject`, `DomainEvent`, UUIDv7 ids, `ExternalRef`, `WorkItemRef`, `Period`, `Clock`, `UnitOfWork` and `EventBus` ports, domain errors → problem+json mapping | Unit tests (with hypothesis) for VOs and invariants |
| S0.4 | Persistence + outbox | Async SQLAlchemy engine/session, Alembic with one version table per schema, `core.outbox`, after-commit dispatcher, in-process event bus | Integration tests against real Postgres |
| S0.5 | Module system | `ModuleDefinition` protocol, module registry + `enabled_modules`, dependency-injector container, architecture tests + **import-linter** contracts (layers, module isolation, pure domain) | A dummy module plugs in with zero edits outside its folder; arch tests fail on a forbidden import |
| S0.6 | Jobs | procrastinate on Postgres, worker started with the server, `JobDefinition` from modules, periodic job support | Test job runs and retries |
| S0.7 | Events stream | `GET /api/v1/events/stream` (SSE) fed by the outbox, `Last-Event-ID` replay | Integration test receives replayed + live events |
| S0.8 | Desktop shell | electron-vite + React 19 + TS strict, Tailwind + shadcn/ui, main process: Docker check → start/create `work-assistant-db` container → free port + token → spawn backend → wait for health; hardened preload bridge; app shell (nav, page header, right panel, status bar), `FeatureModule` registry, ESLint boundaries | `make dev` opens the window with nav and a green "backend/DB" status |
| S0.9 | API codegen | Export OpenAPI from FastAPI, generate TS client (`openapi-typescript` + `openapi-fetch`), TanStack Query setup, SSE client invalidating queries; CI drift check | Renderer shows health via generated client; CI fails on drift |
| S0.10 | Module generator | `make new-module name=<x>` renders backend + frontend module skeletons from templates (`tools/templates/module/`) that already pass arch rules; repo skill `.claude/skills/new-module` that uses it | Generated module passes `make check` with no edits |
| S0.11 | CI + packaging | GitHub Actions: lint, types, arch, backend tests (Postgres service), frontend tests, api-drift, security scans; macOS universal build (PyInstaller backend + electron-builder dmg) on tags | Green pipeline; dmg artifact on a tag |

## Repo-local skills (created as repetition shows up)
- `finish-slice` (S0.3): checks, commit and PR templates, stacked PR merge order.
- `new-module` (S0.10): plan → `make new-module` → shape the module to its feature spec.
Each skill lives in `.claude/skills/<name>/SKILL.md` with templates/scripts next to it.

## Testing in this environment
Integration tests run against the Postgres in `WA_TEST_DATABASE_URL` (decided in S0.4,
instead of testcontainers): `make db-up` locally, the Postgres service in CI, or
`.claude/skills/finish-slice/scripts/local-postgres.sh` where Docker Hub is unreachable.
CI sets `WA_REQUIRE_DB=1`, so a missing database fails the run instead of skipping tests.

## Not in M0
Real feature modules (M1+), code signing/notarization, auto-update, the agent runtime.
