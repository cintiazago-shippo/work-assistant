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

## Install (macOS)
Requires [Docker Desktop](https://www.docker.com/products/docker-desktop/) (the app keeps its
data in a local Postgres container it manages).

1. Download the DMG for your Mac from the latest
   [release](https://github.com/cintiazago-shippo/work-assistant/releases): `arm64` (Apple
   Silicon) or `x64` (Intel). Or build it yourself: `make package`.
2. Drag **Work Assistant** to Applications.
3. The app is not signed with an Apple Developer account, so the first time: **right-click
   the app → Open → Open**. If macOS says it "is damaged":
   ```bash
   xattr -dr com.apple.quarantine "/Applications/Work Assistant.app"
   ```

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
Releases: push a tag `vX.Y.Z` → CI builds both DMGs and drafts a GitHub release.
