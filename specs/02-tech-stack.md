# 02 — Tech Stack

Status: Draft

## Backend (Python)

| Concern | Choice | Notes |
|---------|--------|-------|
| Language | Python 3.12+ | typing everywhere, `mypy --strict` |
| Package/env | **uv** | lockfile committed |
| Web framework | **FastAPI** + Uvicorn | async, OpenAPI out of the box |
| Validation / DTOs | Pydantic v2 | only in `application` DTOs and `interface` schemas, not in `domain` |
| ORM | SQLAlchemy 2.0 (async) + psycopg 3 | imperative mapping or separate ORM models — domain stays persistence-ignorant |
| Migrations | Alembic | one branch/version table per module schema |
| Jobs | procrastinate (Postgres-based) | retries, scheduling (cron-like) |
| DI | `dependency-injector` or a small hand-written container | wired only in `bootstrap.py` |
| Agents | **Claude Agent SDK (Python)** behind `AgentRunnerPort` | provider-agnostic port; see 04 |
| MCP | Official `mcp` Python SDK (client + server) | |
| Search | Postgres full-text + **pgvector** | embeddings for Study notes & semantic search |
| Git | `git` CLI via subprocess wrapper (worktrees) | |
| Logging | structlog | |
| Lint/format | ruff (lint + format) | |
| Types | mypy strict | |
| Tests | pytest, pytest-asyncio, testcontainers (Postgres), hypothesis (domain) | |
| Arch rules | import-linter | layer + module isolation contracts |
| Packaging | PyInstaller (one-dir) bundled into the Electron app | |

## Desktop / Frontend

| Concern | Choice |
|---------|--------|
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
| API client | `openapi-typescript` + `openapi-fetch` generated from backend OpenAPI |
| Tests | Vitest + Testing Library; Playwright (Electron) for E2E |
| Lint/format | ESLint + Prettier (or Biome) |
| Packaging | electron-builder (dmg / AppImage / nsis), auto-update via GitHub Releases |

## Data

| Concern | Choice |
|---------|--------|
| Database | **PostgreSQL 16** + pgvector extension |
| Dev | `docker compose up db` |
| Packaged app | Option A (default): user-provided Postgres (Docker/Homebrew) with a first-run wizard; Option B (P1): bundled Postgres binaries managed by Electron main. See [ADR-0003](adr/0003-postgres-local.md). |

## Repo & tooling

- Monorepo: `backend/`, `desktop/`, `specs/`, `docs/`, `.github/`.
- Task runner: `just` (or `make`) with `just dev`, `just test`, `just lint`, `just gen-api`.
- Pre-commit hooks: ruff, mypy, eslint, prettier, import-linter, gitleaks.
- CI: GitHub Actions (lint, type check, tests, architecture tests, build artifacts).
- Conventional Commits + release-please for versioning/changelog.
