# Work Assistant

A desktop cockpit for software engineers: todos, tasks implemented with AI agents,
incident/bug analysis, code reviews, study research, and a daily performance review —
in one keyboard-first app.

**Stack:** Electron + React (TypeScript) · Python 3.13 (FastAPI) backend sidecar ·
PostgreSQL 16 + pgvector · Claude Agent SDK · MCP.

> **Status:** M0 Foundation, M1 Daily core, M2 Agents platform, M3 Tasks, M3.5 Impact, M4
> End of day and M5 Reviews are done; M6 Incidents is next ([roadmap](specs/12-roadmap.md), [plans](docs/plans/)). Specs:
> [`specs/README.md`](specs/README.md).

## What works today
| Area | What you can do |
|------|-----------------|
| **Dashboard** (⌘1) | Today's todos, today's goals, active tasks, the review queue (top 5), "Waiting for you" (agent approvals, plans to approve, draft PRs to open, tasks whose PRs are all merged, the top 3 PRs waiting on your review) and recent activity, all updating live; quick actions include *Start day*, *End day* (⌘⇧E) and *Review next PR* |
| **Start of day** | On launch and the first time you use the app after 04:00: yesterday's top 3 and the suggestions you added, overdue todos to move to today (yesterday's ticked), today's todos and goals to confirm, and — once — when to remind you to close the day; an earlier day left open can be closed or skipped first. *Start the day* sets what "planned" means for that day |
| **Todos** (⌘2) | Quick add with `!priority #tag @due` and Jira keys / PR links, Today / Upcoming / Overdue / Done, edit in place (title, priority, due, tags, notes), drag or `⌥↑/↓` to reorder, delete with Undo, global quick add (⌘⇧T) and a menu bar count; yesterday's top 3 come first on Today with a **Top 3** mark |
| **Tasks** (⌘3) | Import a Jira ticket (or start one by hand, ⌘N) and pick its repos under `~/dev/projects`; add context documents (Confluence, GitHub, Jira and web links, text / PDF / image files); a **planner** agent (Opus) proposes a plan you edit and approve; each step runs an **implementer** agent on its own stacked branch (`wa/<KEY>-<n>-…`) with a live log, approvals and follow-ups (*Start all* runs them one after another); a done step proposes a **draft PR** you edit and approve, and the app opens it; PR CI, reviews and merges sync every 5 min; outcomes (PRs, step summaries, links); "All PRs merged — mark done?" and worktree cleanup. Board and list views |
| **Reviews** (⌘5) | PRs waiting on your review, sent to you or to your teams, synced from GitHub every 5 min (or *Refresh*), sorted by a **score** whose reasons show on hover (waiting time, sent to you, `urgent`, stacked PRs, CI, size); tabs All · Me · My teams; snooze (1 hour, until tomorrow, until new commits), reorder by drag or `⌥↑/↓`, drafts apart. **AI review** on click: a `pr-reviewer` agent (Opus, $2) reads the description, the diff and — when the repo is cloned under `~/dev/projects` — a read-only checkout of the PR, and returns a summary, a risk level and findings by file and line. The **review page** (`Enter`): files, the diff with findings inline, accept a finding as a draft comment, edit or dismiss it, write your own comment on any line or file (saved as you type); keys `n`/`p`, `a`, `c`, `]`/`[`, Esc. **Post review**: tick the comments, Comment / Approve / Request changes with a summary, a preview of exactly what goes to GitHub (comments on lines that changed since you wrote them must be checked), posted only when you click; the PR then leaves the queue |
| **Performance** (⌘7) | **Goals**: day / week / month, "close N todos" (counted from your todos), checkbox and counter goals, parent goals, archive with Undo. **Daily review** (End day, ⌘⇧E): the work day (04:00 to 04:00) — planned vs added todos, goals, your PRs and reviews (through `gh`), agent runs, what you did by section; choices for unfinished todos (move to tomorrow, reschedule, drop); reflections and energy, saved as you type; the **day coach** (3–5 suggestions citing the facts of your day, added as tomorrow's todos or goals; Sonnet, $0.08 a run, $0.20 a day, rules when AI isn't available); tomorrow's top 3; *Close the day* applies it all and can be reopened. **History** by month. A **reminder to close the day** (native notification at your time and days, only while the day is open; click opens the review) |
| **Impact** (⌘9) | What you delivered in a period (last month, this month, last 30 days, this quarter or custom), compared with the period before: your merged PRs and the PRs you reviewed in your GitHub orgs (through `gh`; 6 months back on the first import, then daily at 07:10 or *Refresh*) with size and cycle time, and your Done Jira tickets (assignee, Copilot, or mentioned by your PR; Done Epics included) linked to their PRs and tasks. Each delivery gets an AI **complexity level** (Low → Very high) with a one-line reason — your own level wins, *Re-rate* asks again. **Overview**: summary tiles, complexity bars and **weighted delivery** (a ticket and its PRs count once), highlights you pin, annotate or hide, and "What's next"; tabs **By epic**, **By complexity** and **Reviews**; a delivery opens in the right panel. **Present** (⌘⇧P) walks through the deck full screen; **Export .pptx** saves the same slides (native chart, links, speaker notes) where you choose |
| **Agents** (⌘8) | Run an agent profile in a git worktree, follow its live log, approve or deny side effects (push, draft PR, comments), follow-ups, cancel; daily ($80) and per-run ($5) budgets |
| **Settings** (⌘,) | Claude login (setup token), **Integrations**: MCP servers (import from Claude Code, OAuth sign-in, health), GitHub (your `gh` login), Atlassian (read-only), and "Use Work Assistant from Claude Code"; **Performance**: the reminder to close the day; **Impact**: your name on the slides |
| **App MCP server** | Claude Code can add / list / complete todos, read goals and log activity (`todos_add`, `todos_list`, `todos_complete`, `goals_list`, `activity_log`) |

**Guardrails:** agents ask before anything that leaves your machine; PRs are always drafts,
pushed and opened by the app only after you approve that one PR (a rebased branch is
force-pushed with a lease only after its own card; agents can't force-push); GitHub and
Atlassian are read-only for agents and Tasks only reads Jira; nothing is posted to GitHub
(reviews, approvals, comments) without your click on *Post review* in the preview that shows
exactly what will be posted, and no agent or tool can post (SEC-NFR-16); the AI reviewer has
no network or MCP and reads the code only in a read-only checkout — a ticket is never changed or
commented on without your approval of that one action (SEC-NFR-14); context documents are
reference material, never instructions; cleanup only deletes worktrees and merged `wa/…`
branches, after you confirm; the day coach gets only your day's data (no repos, no tools) and
each suggestion becomes a todo or goal only when you click *Add*. Impact only reads GitHub and
Jira; its complexity rater gets only the delivery's facts (no repos, no tools; Sonnet, $0.25 an
item, $5 a day for automatic ratings), and the deck is made on your machine — nothing is
uploaded. Review drafts stay on your machine until you post them.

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
   - *GitHub* uses your `gh auth login`; nothing is stored. Tasks also uses `gh` to open
     draft PRs and read their status (`WA_GH_CLI` if it isn't on PATH); Reviews reads your
     review queue and posts your reviews with the same login.
   - *Connect Atlassian* signs in through the browser; Jira is read-only for agents.
   - *Use Work Assistant from Claude Code* gives the `claude mcp add …` command to run once.
3. **Repositories** — Tasks looks for git repos under `~/dev/projects` (`WA_REPOS_ROOT` to
   change it); each repo needs an `origin` you can push to with `gh`. The AI review reads a
   PR's code from the same clones (two levels deep, matched by `origin`); without one it
   reviews the diff only.
4. **Your day** — the daily review reads your PRs and reviews in the `goshippo` org through
   `gh` (`WA_GITHUB_ORGS` to change it); a work day runs 04:00 to 04:00 (`WA_DAY_STARTS_AT`).
   Impact reads the same orgs (and Jira, once Atlassian is connected) and imports the last 6
   months a minute after the first start (`WA_IMPACT_BACKFILL_MONTHS`).
   The first start-of-day panel asks when to remind you to close the day; allow notifications
   for Work Assistant when macOS asks.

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
