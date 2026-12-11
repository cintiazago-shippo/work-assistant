# 11 — Testing & Quality

Status: Draft

## Test pyramid
| Level | Scope | Tools | Notes |
|-------|-------|-------|-------|
| Unit — domain | Entities, invariants, domain services | pytest | No I/O, fast, majority of tests |
| Unit — application | Use cases with in-memory fakes of ports | pytest-asyncio | Fakes, not mocks, for repositories/gateways |
| Integration | Repositories, outbox, job queue, migrations, HTTP API, adapters | pytest + real Postgres | `WA_TEST_DATABASE_URL`; CI uses a Postgres service, locally `make db-up` or `.claude/skills/finish-slice/scripts/local-postgres.sh` (port 55432) |
| External services | MCP servers, OAuth, GitHub, `gh`, Keychain | in-process fakes | see *Fakes* below; never the real services in tests |
| Frontend unit | Components, hooks, pages | Vitest + Testing Library | `fetch` stubbed per test with a small fake backend |
| E2E | Critical journeys in the Electron app | Playwright (Electron) under `xvfb` | `desktop/scripts/e2e-smoke.mjs`, screenshots in `desktop/out/e2e/` |
| Agent evals | Prompt templates & structured outputs per profile | golden datasets + LLM-as-judge rubric | later (M3+), nightly, not on every PR |

Test names reference requirement IDs when they cover one (`test_tod_fr_01_…`,
`test_m2_d14_…`).

## Fakes
- **Agents**: the `demo` profile uses the scripted runtime (no LLM); `ClaudeSdkRunner` is tested
  with a fake SDK client.
- **MCP**: `tests/support/mcp_fixture_server.py` (stdio; extra tool only with the right env
  secret), `tests/support/fake_oauth_mcp.py` (New Relic-like OAuth server: metadata, dynamic
  registration, PKCE check, refresh, scopes; `/authorize` approves at once, so "the browser"
  is any HTTP client following the redirect), `tests/support/fake_github.py` (GitHub REST +
  MCP requiring the `gh` token, recording headers) and `fake_gh()` (a `gh` script).
  The fakes also run standalone (`python -m tests.support.<name>` prints their URL) for the
  e2e.
- **Keychain**: an in-memory `keyring` backend in Python tests. Linux has no Keychain, so the
  e2e uses `keyrings.alt`'s file backend in a temp folder (`PYTHON_KEYRING_BACKEND`; a dev
  dependency, never shipped).
- **Clock**: `FixedClock`; never wall-clock time in assertions (scheduled jobs can fire
  during a test otherwise).

## E2E hooks
Only with `WA_E2E=1`: `globalThis.workAssistantE2E` exposes `showQuickAdd()`, `todosLeft()`
and `openedUrls()` (Playwright can't press OS-wide shortcuts or click in a real browser);
`openExternal` records `http://127.0.0.1` URLs instead of opening them (outside e2e it is
https-only). External services are configured with `WA_GH_CLI`, `WA_GITHUB_API_URL`,
`WA_GITHUB_MCP_URL`, `CLAUDE_CONFIG_DIR`. The e2e database (`work_assistant_e2e`) must start
empty.

## Architecture fitness functions
- import-linter contracts (`backend/.importlinter`): layers (`interface → application →
  domain`), module independence, platform contexts independent of each other and used only
  through `api.py`, `domain`/`application` forbidden imports (fastapi, sqlalchemy, httpx,
  httpx2, mcp, keyring, claude_agent_sdk, …).
- The module generator's output passes `make check` in CI.
- Frontend: eslint — modules import only from `src/shared` and their own folder.
- Merged migrations never change (`scripts/check-migrations-immutable.sh`).
- Ruff rule N818 is off so domain errors keep ubiquitous-language names (`NotFound`, not
  `NotFoundError`).

## CI (GitHub Actions, `.github/workflows/ci.yml`)
Jobs run only for the parts that changed (`detect`):
1. `backend`: ruff (lint + format), mypy strict, import-linter, pytest with Postgres
2. `desktop`: eslint, prettier, tsc, vitest, build
3. `desktop-e2e`: dev build + backend from source, Playwright under xvfb
4. `package-smoke`: frozen backend (PyInstaller) + electron-builder Linux dir, e2e against it
5. `api-drift`: regenerate the client, fail on diff
6. `module-generator`: generate a module, `make check`
7. `security`: pip-audit, npm audit, gitleaks; `repo-hygiene`: immutable migrations
macOS DMGs are built locally (`make package`); no release workflow yet.
