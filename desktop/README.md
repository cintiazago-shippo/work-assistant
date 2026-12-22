# Work Assistant — desktop

Electron + React (TypeScript). Architecture: `specs/01-architecture.md` §5–6.

Needs Node 22.12+ (`.nvmrc`); `make` stops with instructions on older versions.

```bash
make db-up        # from the repo root: dev Postgres in Docker (port 54330; `make ports` checks)
make dev          # Electron + Vite dev server; the app starts the backend with `uv`
make dev-managed-db   # same, but the app runs its own Postgres container (like the real app)
make check        # lint, format, types, unit tests (backend + desktop)
make e2e          # build + launch the real app and drive every section (needs make db-up)
```

The e2e smoke (`scripts/e2e-smoke.mjs`) starts fake MCP / OAuth / GitHub / Atlassian /
New Relic / incident.io / Slack servers, a fake `gh` and local git repos with a bare `origin`, and checks todos, goals, the
dashboard, an agent run with an approval, integrations, the app MCP server, and a whole task:
Jira import → context documents → planner → approve → _Start all_ (scripted implementer
commits on stacked branches) → draft PR card → PR opened → In review → Refresh → merged →
"mark done?" → cleanup, Impact (⌘9 → Refresh → last month's PR with its size and cycle time
under the Jira ticket it closes, the PR I reviewed, tickets by epic → the AI rating and my
level → pin and note a highlight → the delivery panel → What's next → present (⌘⇧P) to the
Highlights and closing slides → Export .pptx, saved to `WA_E2E_SAVE_DIR`, holds the note),
Reviews (⌘5 → Refresh → my request and my team's in score order → snooze until tomorrow and
back → AI review with the scripted `pr-reviewer` → the review page: accept the finding, a
file comment, back and the queue counts 2 drafts, open again → tick one, summary, the preview
→ Post review → the fake GitHub got exactly that comment and the PR left → the dashboard's
review queue and Review next PR), Incidents (⌘4 → New investigation from an incident.io link →
its incident, AI findings, updates and timeline collected → Investigate with the scripted
investigator → the run and its log → the dashboard's Incidents widget and _Investigation
ready_ → mark the root cause, reject one, a timeline note → Write a failing test (the scripted
reproducer commits an `npm test` test on `wa/inv-1-repro`, the app runs it again: fails as
expected) → Create fix task → the task with "From investigation #1" and the failing test →
Resolve (prefilled) → Close → a New Relic link (title filled, error-rate chart, stack trace,
deployments), a Jira key and a Slack thread collected), and the end of the day: End day (⌘⇧E) → choices for unfinished
todos and a reflection → the day coach's suggestion added as a todo → a typed top-3 item →
close → History → the moved todo shows up tomorrow, then the next morning (the app relaunched
with the backend's clock 24 h ahead, `WA_ENV=test WA_TEST_NOW_OFFSET=24`): the start-of-day
panel with yesterday's top 3 and the reminder step (set to 04:00, so it's due) → Start the day
→ Todos shows it first with its Top 3 mark → the main process's reminder to close the day
(recorded, not shown, in e2e) fires once → clicking it opens Daily review → Settings →
Performance.
Screenshots land in `out/e2e/`.

## Layout

```
electron/main/     main process: startup (Docker → database → backend), window, IPC,
                   menu bar count, the reminder to close the day (native notification),
                   present mode's full screen, saving the exported deck
electron/preload/  the only bridge to the page: window.workAssistant (typed in electron/shared)
electron/shared/   types shared by main, preload and renderer
src/app/           shell, startup screen, router, module registry
src/shared/        API client, connection store, UI components (no feature code)
src/modules/<id>/  one folder per section; imports only src/shared and itself
                   dashboard · todos · tasks · incidents · reviews · performance · impact ·
                   agents · settings
```

Server state uses TanStack Query (keys start with the module id, so live events from the
backend refresh them); UI state uses Zustand. Pages can put details in the shell's right
panel with `<DetailsPanel>` (`src/shared/ui`); Tasks uses it for a step's live log,
approvals and follow-ups, Reviews for a PR's AI review and, on the review page, the
description, the AI summary, draft comments and the submit box, Incidents for an agent run's
live log. Modules can add overlays (the start-of-day panel), dashboard
widgets and quick actions, status items and Settings sections. Shortcuts: ⌘1–9 sections, ⌘,
settings, ⌘N new task (Tasks and the dashboard) or new investigation (Incidents), ⌘⇧E end day (today's Daily review), ⌘⇧T
quick add from anywhere (a small window), ⌘Z undo after a delete or archive, ⌘⇧P present on the
Impact page, Esc skips the start-of-day panel for today; on Reviews `j`/`k`, `Enter`, `s`,
`⌥↑/↓`, and on a review page `n`/`p`, `a`, `c`, `]`/`[`, `⌘Enter` (the post preview), Esc.

## How startup works

1. `WA_DATABASE_URL` set (dev) → use it. Otherwise check Docker, then create/start the
   `work-assistant-db` container (`127.0.0.1:54329`, volume `work_assistant_pgdata`). Its
   password is generated once and stored encrypted with the OS keychain (`safeStorage`).
2. Spawn the backend on a free port with a random session token (`WA_PORT`,
   `WA_SESSION_TOKEN` in its environment), wait for `/api/v1/health`.
3. The renderer gets `{apiBaseUrl, token}` through the preload bridge and shows the shell.
   A crashed backend is restarted (3 times per 5 minutes) with the same port and token.

The packaged app serves the renderer from `app://work-assistant` (CSP, no Node access,
sandboxed, links open in the default browser).
