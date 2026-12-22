# 12 — Roadmap

Status: Draft

Each milestone is a set of vertical slices; each slice = one small PR following the SDD loop.
A milestone is closed by a docs PR that updates the READMEs (10 §5).

| Milestone | Scope | Exit criteria | Status |
|-----------|-------|---------------|--------|
| **M0 — Foundation** | Monorepo, tooling, CI; backend skeleton (shared kernel, module registry, outbox, event bus, job queue, SSE); Electron shell spawning backend; Postgres via Docker; generated API client; `make new-module`; architecture tests | App opens, shows empty shell with nav; health green; CI green | Done (2026-12-08, PRs up to #14) |
| **M1 — Daily core** | F7 Todos (P0), F1 Dashboard (P0 widgets for todos/goals), F6 Goals (P0), activity log | Can plan the day with todos & goals from the dashboard | Done (2026-12-08, PRs #21–#28) |
| **M2 — Agents platform** | Agent runtime (Claude Agent SDK adapter), profiles, approvals, live log panel, MCP hub + settings UI, GitHub & Atlassian gateways, app MCP server (todos tools) | Can run a profile against a worktree and approve a side effect | Done (2026-12-14, PRs #30–#40) |
| **M3 — Tasks** | F3 P0 (Jira import, planner, implementer, outcomes, draft PR) | Ticket → draft PR flow works end-to-end | Done (2026-12-16, PRs #41–#54) |
| **M3.5 — Impact** | F8 Impact (new section ⌘9): delivered work from GitHub, Jira and the app with size, flow and AI complexity ratings; curated highlights; present mode; .pptx export ([plan](../docs/plans/M3.5-impact.md)) | I present last month to my manager from the app and export the deck | Done (2026-12-18, PRs #56, #65–#70) |
| **M4 — End of day** | F6 daily review + day-coach suggestions, start-of-day flow | Close the day and get actionable suggestions | Done (2026-12-17, PRs #57–#63) |
| **M5 — Reviews** | F4 P0 ([plan](../docs/plans/M5-reviews.md)) | Review queue + AI review + submit | Done (2026-12-21, PRs #72–#78) |
| **M6 — Incidents** | F2 P0 + INC-FR-06 ([plan](../docs/plans/M6-incidents.md)) | Investigation with signals, hypotheses, fix task | In progress (plan approved 2026-12-21) |
| **M7 — Study** | F5 P0 ([plan](../docs/plans/M7-study.md)) | Subject research with summaries & notes search | In progress (plan approved 2026-12-22) |
| **M8 — Polish & P1s** | Dashboard customization, most-used, weekly/monthly reports, packaging/notarization, auto-update | v1.0 release on GitHub Releases | Planned |

## Decisions (2026-12-08)
| # | Question | Decision | Affects |
|---|----------|----------|---------|
| D1 | LLM account | ~~Company Anthropic API key~~ → **my Shippo Claude Code login** (`claude setup-token`, Keychain); an API key also works (changed in M2-D1, 2026-12-09) | SEC-NFR-10, 04 §1 |
| D2 | Observability for incidents | **New Relic** (MCP) only for v1; Sentry/Datadog adapters stay optional | F2, 04 §6 |
| D3 | Repos location | Repos live under **`~/dev/projects`**; the app scans it to find and suggest repos | TSK-FR-02 |
| D4 | Postgres provisioning | **Docker** (`pgvector/pgvector:pg16`) for dev and the packaged app; no bundled Postgres | ADR-0003 |

## Open questions
1. Repo visibility on GitHub: private (recommended) or public?
