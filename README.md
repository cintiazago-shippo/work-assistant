# Work Assistant

A desktop cockpit for software engineers: todos, tasks implemented with AI agents,
incident/bug analysis, code reviews, study research, and a daily performance review —
in one keyboard-first app.

**Stack:** Electron + React (TypeScript) · Python 3.12 (FastAPI) backend sidecar ·
PostgreSQL 16 + pgvector · Claude Agent SDK · MCP.

> Status: M0 (foundation) done; sections arrive from M1. Specs: [`specs/README.md`](specs/README.md).

## Repository layout (target)
```
specs/      # source of truth: vision, architecture, feature specs, ADRs
backend/    # Python FastAPI sidecar (clean architecture, modular monolith)
desktop/    # Electron main + React renderer
docs/       # plans, guides
.claude/    # Claude Code commands, sub-agents, settings
```

## Install (macOS, local build)
Requires [Docker Desktop](https://www.docker.com/products/docker-desktop/) (the app keeps its
data in a local Postgres container it manages), plus the development tools below.

```bash
make setup && make package     # builds desktop/release/Work-Assistant-<version>-<arch>.dmg
```
Open the DMG and drag **Work Assistant** to Applications. The app is ad-hoc signed (no Apple
Developer account); a locally built app opens normally. If macOS ever blocks it: right-click
the app → Open, or `xattr -dr com.apple.quarantine "/Applications/Work Assistant.app"`.

## Development
Needs Node 22.12+ (`.nvmrc`), [uv](https://docs.astral.sh/uv/) and Docker.
```bash
make setup               # dependencies + git hooks
make ports               # check the dev ports are free (change them in .env)
make db-up && make dev   # dev Postgres + the app (starts the backend itself)
make check               # lint, types, architecture rules, tests
make new-module name=x   # new section (see .claude/skills/new-module)
make package             # build the app for this Mac (desktop/release/*.dmg)
```
