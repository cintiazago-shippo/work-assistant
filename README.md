# Work Assistant

A desktop cockpit for software engineers: todos, tasks implemented with AI agents,
incident/bug analysis, code reviews, study research, and a daily performance review —
in one keyboard-first app.

**Stack:** Electron + React (TypeScript) · Python 3.13 (FastAPI) backend sidecar ·
PostgreSQL 16 + pgvector · Claude Agent SDK · MCP.

> **Status:** M0 Foundation, M1 Daily core and M2 Agents platform are done; M3 Tasks is in
> progress ([roadmap](specs/12-roadmap.md), [plans](docs/plans/)). Specs:
> [`specs/README.md`](specs/README.md).

## What works today
| Area | What you can do |
|------|-----------------|
| **Dashboard** (⌘1) | Today's todos, today's goals, "Waiting for you" (agent approvals) and recent activity, all updating live |
| **Todos** (⌘2) | Quick add with `!priority #tag @due` and Jira keys / PR links, Today / Upcoming / Overdue / Done, edit in place (title, priority, due, tags, notes), drag or `⌥↑/↓` to reorder, delete with Undo, global quick add (⌘⇧T) and a menu bar count |
| **Performance** (⌘7) | Day / week / month goals: "close N todos" (counted from your todos), checkbox and counter goals, parent goals, archive with Undo |
| **Agents** (⌘8) | Run an agent profile in a git worktree, follow its live log, approve or deny side effects (push, draft PR, comments), follow-ups, cancel; daily ($80) and per-run ($5) budgets |
| **Settings** (⌘,) | Claude login (setup token), **Integrations**: MCP servers (import from Claude Code, OAuth sign-in, health), GitHub (your `gh` login), Atlassian (read-only), and "Use Work Assistant from Claude Code" |
| **App MCP server** | Claude Code can add / list / complete todos, read goals and log activity (`todos_add`, `todos_list`, `todos_complete`, `goals_list`, `activity_log`) |

**Guardrails:** agents ask before anything that leaves your machine; PRs are always drafts;
GitHub and Atlassian are read-only for agents; a Jira ticket is never changed or commented
on without your approval of that one action (SEC-NFR-14). Tasks (Jira ticket → plan →
agent → draft PR) arrive with M3.

## Repository layout
```
specs/      # source of truth: vision, architecture, feature specs, ADRs
backend/    # Python FastAPI sidecar (clean architecture, modular monolith) — backend/README.md
desktop/    # Electron main + React renderer — desktop/README.md
docs/plans/ # one plan per milestone / slice (decisions, slices, done-when)
.claude/    # Claude Code skills (new-module, finish-slice, finish-milestone) and settings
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

## First run
1. **Claude** — install [Claude Code](https://docs.claude.com/en/docs/claude-code), run
   `claude setup-token` and paste the token in **Settings → Claude** (kept in the Keychain).
   Agents use the `claude` installed on your Mac (`WA_CLAUDE_CLI` to point elsewhere).
2. **Integrations** (Settings → Integrations):
   - *Import from Claude Code* copies your MCP servers once (secrets go to the Keychain);
     OAuth servers (New Relic, …) show **Sign in**.
   - *GitHub* uses your `gh auth login`; nothing is stored.
   - *Connect Atlassian* signs in through the browser; Jira is read-only for agents.
   - *Use Work Assistant from Claude Code* gives the `claude mcp add …` command to run once.

## Development
Needs Node 22.12+ (`.nvmrc`), [uv](https://docs.astral.sh/uv/) and Docker.
```bash
make setup               # dependencies + git hooks
make ports               # check the dev ports are free (change them in .env)
make db-up && make dev   # dev Postgres + the app (starts the backend itself)
make check               # lint, types, architecture rules, tests (run before a PR)
make e2e                 # build and drive the real app (needs make db-up)
make new-module name=x   # new section (see .claude/skills/new-module)
make gen-api             # regenerate the OpenAPI schema + TypeScript client after API changes
make package             # build the app for this Mac (desktop/release/*.dmg)
make help                # every command
```

How we work (specs first, one plan per milestone, one PR per slice, specs and READMEs kept
current): [`CLAUDE.md`](CLAUDE.md) and [`specs/10-ai-driven-development.md`](specs/10-ai-driven-development.md).
