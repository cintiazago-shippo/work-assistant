# 02 — Tech Stack

Status: Draft

## Backend (Python)

| Concern | Choice | Notes |
|---------|--------|-------|
| Language | Python 3.13 | typing everywhere, `mypy --strict` |
| Package/env | **uv** | lockfile committed |
| Web framework | **FastAPI** + Uvicorn | async, OpenAPI out of the box |
| Validation / DTOs | Pydantic v2 | only in `application` DTOs and `interface` schemas, not in `domain` |
| ORM | SQLAlchemy 2.0 (async) + psycopg 3 | imperative mapping or separate ORM models — domain stays persistence-ignorant |
| Migrations | Alembic | one branch/version table per module schema |
| Jobs | procrastinate (Postgres-based) | retries, scheduling (cron-like) |
| DI | `dependency-injector` | wired only in `bootstrap.py` |
| Agents | **Claude Agent SDK (Python)** behind `AgentRunner`, running the **Claude Code CLI installed on the Mac**, signed in with my Shippo Claude Code login (M2-D1) | provider-agnostic port; see 04 |
| MCP | Official `mcp` Python SDK (client + server) | |
| Search | Postgres full-text + **pgvector** | embeddings for Study notes & semantic search |
| Git | `git` CLI via subprocess wrapper (worktrees) | |
| Logging | structlog | |
| Lint/format | ruff (lint + format) | |
| Types | mypy strict | |
| Tests | pytest, pytest-asyncio, testcontainers (Postgres), hypothesis (domain) | |
| Arch rules | import-linter | layer + module isolation contracts |
| Packaging | PyInstaller one-folder build (`backend/packaging/`), copied into the app as `resources/backend/`; `make backend-binary` | |

## Desktop / Frontend

| Concern | Choice |
|---------|--------|
| App identity | Name **Work Assistant**, bundle id `com.cintiazago.workassistant` |
| Shell | **Electron** (latest stable) via **electron-vite** |
| Language | TypeScript (strict) |
| UI | **React 19** |
| Routing | React Router |
| Server state | TanStack Query |
| Client state | Zustand |
| Styling / components | Tailwind CSS + shadcn/ui (Radix primitives) |
| Forms | react-hook-form + zod |
| Command palette | cmdk |
| Markdown rendering | react-markdown + rehype-highlight (agent outputs, summaries) |
| Diff viewer | react-diff-view (code reviews, agent changes) |
| Charts | Recharts (performance section) |
| API client | `openapi-typescript` + `openapi-fetch` generated from backend OpenAPI (an npm `overrides` entry lets `openapi-typescript`, which asks for TypeScript 5, use our TypeScript 6; its output is checked by typecheck and the api-drift job) |
| Tests | Vitest + Testing Library; Playwright (Electron) for E2E |
| Lint/format | ESLint + Prettier + eslint-plugin-boundaries |
| Packaging | electron-builder: one DMG per architecture (Apple Silicon `arm64`, Intel `x64`; the bundled backend is a native binary per arch, so no universal build), ad-hoc signed, not notarized (no Apple Developer account yet). Built locally with `make package` for now; a release workflow (GitHub releases) and auto-update later |
| Package manager | npm |

## Data

| Concern | Choice |
|---------|--------|
| Database | **PostgreSQL 16** + pgvector extension |
| Dev | `docker compose up db` |
| Packaged app | **Docker** container `pgvector/pgvector:pg16` started/checked by the app on launch (decision D4). See [ADR-0003](adr/0003-postgres-local.md). |

## Repo & tooling

- Monorepo: `backend/`, `desktop/`, `specs/`, `docs/`, `.github/`.
- Task runner: `make` with `make dev`, `make test`, `make check`, `make gen-api`, `make new-module name=<x>`.
- Pre-commit hooks: ruff, mypy, eslint, prettier, import-linter, gitleaks.
- CI: GitHub Actions (lint, type check, tests, architecture tests, build artifacts).
- Git flow: one branch + draft PR per slice; never push to `main` directly.
- Conventional Commits + release-please for versioning/changelog.
