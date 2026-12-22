# Work Assistant — backend

Python 3.13 FastAPI sidecar started by the desktop app. Architecture:
`specs/01-architecture.md`; conventions: `CLAUDE.md`.

```bash
uv sync                      # install
make dev-backend             # from repo root: run with reload on 127.0.0.1:58765 (WA_BACKEND_DEV_PORT), token "dev-token"
make check                   # lint, types, architecture rules (import-linter), tests
make test-unit               # unit tests only (no database)
make migration schema=<x> m="…"   # new migration for one module's schema
```

The Electron main process starts it with `WA_SESSION_TOKEN` and `WA_PORT` in the
environment. Every request needs `Authorization: Bearer <token>`, except the app MCP
server (its own token) and the per-run MCP proxy (a per-run key).

`work-assistant-server mcp` runs the app MCP server over stdio for Claude Code: a bridge to
the running app (it reads `WA_PORT` and the token from the Keychain).

## Layout
```
src/work_assistant/
  app/            settings, bootstrap (the only wiring), FastAPI app, CLI
  shared_kernel/  domain base classes, events, outbox, job queue, MCP tool contract
  platform/       always-on contexts, used by modules through their api.py
    activity/       the activity log (fed by ActivityEvents)
    agents/         agent runs, approvals + policy, profiles, Claude Agent SDK runner
    integrations/   MCP connections, OAuth sign-in, Keychain secrets, GitHub / Jira gateways,
                    the one GitHub write (a review I posted, SEC-NFR-16), the incident
                    sources (New Relic, incident.io, Slack) and their read-only MCP reader
    mcp_server/     the app's own MCP server (HTTP + stdio bridge)
  modules/        one bounded context each (own schema, routes at /api/v1/<name>)
    todos/  performance/  tasks/  impact/  reviews/  incidents/
tests/            unit/, integration/ (Postgres), architecture/, support/ (fakes: MCP, OAuth, GitHub, Atlassian,
                  New Relic, incident.io, Slack)
```
Each module and context has `domain/` (pure Python), `application/` (use cases + ports),
`infrastructure/` (SQLAlchemy, adapters), `interface/` (router, MCP tools) and `api.py`.

Built-in agent profiles (`platform/agents/profiles/`): `general`, `demo` (scripted),
`planner` (Opus, read-only worktrees, structured plan), `implementer` (Opus, $10, one plan
step on its branch; returns the PR title and body), `day-coach` (Sonnet, no workspace or
tools, $0.08 a run; suggestions citing the day's facts), `complexity-rater` (Sonnet, no
workspace or tools, $0.25 an item; Impact's Low → Very high level with a reason), `pr-reviewer`
(Opus, $2, 60 turns, 20 min, read-only; no MCP; the PR's description and diff as context
files and, when the repo is cloned, a read-only checkout of the PR head; summary, risk and
findings), `incident-investigator` (Opus, $3, 60 turns, 20 min, read-only, repo optional;
read-only New Relic, incident.io, Slack, Atlassian and GitHub tools; the investigation and its
signals as context files and the clone at the deployed commit; ranked hypotheses, timeline
entries, new signals), `bug-reproducer` (Opus, $5, 60 turns, 30 min; its own worktree on a
local branch `wa/inv-<n>-repro`; no MCP; test runners and local git without asking; returns
the test and how to run it — the app runs it again for the verdict). A YAML with the same id in
`<WA_DATA_DIR>/agents/` replaces one. Background jobs include `tasks.sync_prs` (every 5 min:
the PRs of tasks in review), `reviews.sync` (every 5 min: PRs waiting on my review in my
orgs, sent to me or my teams), `impact.import` (daily at 07:10: my merged PRs and reviews from
GitHub and my Done Jira tickets; the first run starts a minute after startup), `impact.rate`
(every 30 min: rates new deliveries within `WA_IMPACT_RATING_DAILY_USD`), `incidents.collect`
(when an investigation opens with a source or one is added, and on *Collect again*: reads
its sources in parallel, 25 s each, one retry) and `performance.open_day` (at the day start: the day's record and
its planned snapshot). The reminder to close the day is timed by the desktop's main process
from `GET /performance/reminder`.

The Impact deck is also written as a PowerPoint file on this machine with **python-pptx**
(`GET /impact/deck.pptx`, `modules/impact/infrastructure/pptx_writer.py`); nothing is uploaded.

## Settings (`WA_` environment variables)
| Variable | Default | What it does |
|----------|---------|--------------|
| `WA_DATABASE_URL` | set by the app | Postgres (`postgresql+psycopg://…`) |
| `WA_PORT` | 58765 | Port on 127.0.0.1 |
| `WA_TIMEZONE` | the Mac's | Days, weeks and goals |
| `WA_ENABLED_MODULES` | all | JSON list of the modules to load, e.g. `["todos","performance"]` |
| `WA_JIRA_BASE_URL` | `https://shippo.atlassian.net` | Jira links and the Atlassian site |
| `WA_ATLASSIAN_MCP_URL` | `https://mcp.atlassian.com/v2/mcp` | Atlassian's MCP server |
| `WA_GITHUB_MCP_URL` | GitHub's `/readonly` MCP | GitHub MCP for runs |
| `WA_NEWRELIC_MCP_URL` | `https://mcp.newrelic.com/mcp/` | New Relic's MCP server (Incidents; another region or a proxy) |
| `WA_INCIDENTIO_MCP_URL` | `https://mcp.incident.io/mcp` | incident.io's MCP server (Incidents; API key) |
| `WA_SLACK_MCP_URL` | `https://mcp.slack.com/mcp` | Slack's MCP server (Incidents; reads threads) |
| `WA_AGENTS_MAX_PARALLEL` | 3 | Agent runs at once |
| `WA_AGENTS_DAILY_BUDGET_USD` / `WA_AGENTS_RUN_BUDGET_USD` | 80 / 5 | Budgets (runs pause / fail) |
| `WA_CLAUDE_CLI` | `claude` on PATH | Claude Code CLI used by agents |
| `WA_REPOS_ROOT` | `~/dev/projects` | Where Tasks finds git repositories, the AI review a PR's clone, and Incidents the clone to investigate and write a failing test in |
| `WA_DAY_STARTS_AT` | `04:00` | When a work day starts (daily review; a review snoozed "until tomorrow" wakes then); work before it counts for the day before |
| `WA_GITHUB_ORGS` | `goshippo` | GitHub organizations the daily review, Impact, Reviews and Incidents (PRs that mention a Jira key) read (comma-separated) |
| `WA_IMPACT_BACKFILL_MONTHS` | 6 | How many months back Impact's first GitHub import reads (1–24) |
| `WA_IMPACT_RATING_DAILY_USD` | 5 | What Impact's automatic complexity ratings may spend a day, USD (*Rate* / *Re-rate* not counted) |
| `WA_ENV` | `prod` | `prod`, `dev` or `test`; only `test` turns on test-only settings |
| `WA_TEST_NOW_OFFSET` | `0` | With `WA_ENV=test` only: hours (−48…48) added to the backend's clock, e.g. `24` for "tomorrow morning" in the e2e |
| `WA_GH_CLI` | `gh` on PATH (or Homebrew's) | GitHub CLI for the GitHub gateway and draft PRs |
| `WA_GITHUB_API_URL` | `https://api.github.com` | GitHub REST API (tests point it at a fake) |
| `WA_DATA_DIR` | `~/.work-assistant` | Logs, worktrees, run folders, context files, user agent profiles (`agents/*.yaml`) |
| `WA_TEST_DATABASE_URL` | — | Postgres for integration tests |
