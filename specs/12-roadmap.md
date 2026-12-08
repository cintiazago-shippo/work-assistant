# 12 — Roadmap

Status: Draft

Each milestone is a set of vertical slices; each slice = one small PR following the SDD loop.

| Milestone | Scope | Exit criteria |
|-----------|-------|---------------|
| **M0 — Foundation** | Monorepo, tooling, CI; backend skeleton (shared kernel, module registry, outbox, event bus, job queue, SSE); Electron shell spawning backend; Postgres via Docker; generated API client; `just new-module`; architecture tests | App opens, shows empty shell with nav; health green; CI green |
| **M1 — Daily core** | F7 Todos (P0), F1 Dashboard (P0 widgets for todos/goals), F6 Goals (P0), activity log | Can plan the day with todos & goals from the dashboard |
| **M2 — Agents platform** | Agent runtime (Claude Agent SDK adapter), profiles, approvals, live log panel, MCP hub + settings UI, GitHub & Atlassian gateways, app MCP server (todos tools) | Can run a profile against a worktree and approve a side effect |
| **M3 — Tasks** | F3 P0 (Jira import, planner, implementer, outcomes, draft PR) | Ticket → draft PR flow works end-to-end |
| **M4 — End of day** | F6 daily review + day-coach suggestions, start-of-day flow | Close the day and get actionable suggestions |
| **M5 — Reviews** | F4 P0 | Review queue + AI review + submit |
| **M6 — Incidents** | F2 P0 | Investigation with signals, hypotheses, fix task |
| **M7 — Study** | F5 P0 | Subject research with summaries & notes search |
| **M8 — Polish & P1s** | Dashboard customization, most-used, weekly/monthly reports, packaging/notarization, auto-update | v1.0 release on GitHub Releases |

## Open questions (to decide before M2/M3)
1. LLM account: personal Anthropic key or company org key? (affects SEC-NFR-10)
2. Which observability MCP servers are available at work (Sentry, New Relic, Datadog)?
3. Repos location convention (e.g. `~/dev/shippo/*`) for auto-detecting repos from Jira projects.
4. Bundled Postgres (ADR-0003 phase 2) needed for v1 or is Docker fine?
5. Repo visibility on GitHub: private (recommended, may contain work-specific configs) or public?
