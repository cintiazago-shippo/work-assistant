# 11 — Testing & Quality

Status: Draft

## Test pyramid
| Level | Scope | Tools | Notes |
|-------|-------|-------|-------|
| Unit — domain | Entities, invariants, domain services | pytest, hypothesis | No I/O, fast, majority of tests |
| Unit — application | Use cases with in-memory fakes of ports | pytest-asyncio | Fakes, not mocks, for repositories/gateways |
| Integration | Repositories, outbox, job queue, migrations | testcontainers Postgres | Real DB |
| Contract | API (OpenAPI snapshot), MCP gateways (recorded tool responses), app MCP server tools | schemathesis, recorded fixtures | Detect breaking changes |
| Agent evals | Prompt templates & structured outputs per profile | golden datasets + LLM-as-judge rubric | Run nightly / on prompt changes, not on every PR |
| Frontend unit | Components, hooks | Vitest + Testing Library + MSW | |
| E2E | Critical journeys in the packaged Electron app | Playwright (Electron) | Fake agent runner adapter for determinism |

## Architecture fitness functions
- import-linter contracts: layers (`interface → application → domain`), module independence,
  `domain` forbidden imports (fastapi, sqlalchemy, httpx, mcp, anthropic).
- Test that every module in `modules/` exposes a `ModuleDefinition` and owns a schema.
- Frontend: eslint `boundaries` plugin — modules import only from `shared/` and their own folder.

## Deterministic agents in tests
`FakeAgentRunner` adapter replays scripted event streams, so UI and use cases are tested
without LLM calls.

## CI (GitHub Actions)
1. `lint` (ruff, eslint, prettier), `types` (mypy, tsc)
2. `arch` (import-linter, boundaries)
3. `test-backend` (unit + integration with Postgres service), `test-frontend`
4. `api-drift` (regenerate client, fail on diff)
5. `build` (PyInstaller + electron-builder) on macOS/Linux/Windows for tags
6. `security` (pip-audit, npm audit, gitleaks)
