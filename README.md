# Work Assistant

A desktop cockpit for software engineers: todos, tasks implemented with AI agents,
incident/bug analysis, code reviews, study research, and a daily performance review —
in one keyboard-first app.

**Stack:** Electron + React (TypeScript) · Python 3.12 (FastAPI) backend sidecar ·
PostgreSQL 16 + pgvector · Claude Agent SDK · MCP.

> Status: specification phase. Start at [`specs/README.md`](specs/README.md).

## Repository layout (target)
```
specs/      # source of truth: vision, architecture, feature specs, ADRs
backend/    # Python FastAPI sidecar (clean architecture, modular monolith)
desktop/    # Electron main + React renderer
docs/       # plans, guides
.claude/    # Claude Code commands, sub-agents, settings
```

## Development (once M0 is implemented)
```bash
docker compose up -d db
just dev        # backend + electron in watch mode
just check      # lint, types, architecture rules, tests
```
