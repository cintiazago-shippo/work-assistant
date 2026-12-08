# Plan — M1 Daily core

Status: **Done** — all slices implemented (S1.7 in review), 2026-12-08 · Milestone: M1 (specs/12-roadmap.md)

Goal: plan the day with todos and goals from the dashboard. Exit criteria from the roadmap:
*can plan the day with todos & goals from the dashboard*.

Specs: F7 Todos (`TOD-*`), F6 Goals (`PRF-FR-01..03`), F1 Dashboard (`DSH-FR-01, 03, 04`,
`DSH-NFR-02`), 03 Domain model (Todo, Goal, ActivityEntry), 05 API conventions.

## Decisions for M1 (2026-12-08)
| # | Topic | Decision |
|---|-------|----------|
| M1-D1 | Jira links | Jira keys in a todo (e.g. `CET-88`) link to `https://shippo.atlassian.net/browse/<KEY>`. Base URL is a backend setting (`WA_JIRA_BASE_URL`), shown in Settings; editable from the UI when integrations settings arrive (M2). |
| M1-D2 | Dashboard data | **Frontend widgets query their own module APIs.** Modules contribute widgets through `FeatureModule.widgets`; the dashboard only lays them out. A backend `GET /dashboard` (DSH-NFR-01) arrives when external data needs caching (M2+). |
| M1-D3 | Goal types | **Close N todos** (automatic), **manual checkbox**, **manual counter** (type progress yourself, e.g. 2/3 PRs merged). PR/review/study metrics come with their modules (M3, M5, M7). |
| M1-D4 | Quick add outside the app | **In M1**: global `⌘⇧T` opens a small quick-add window from any app; menu bar icon with todos left today and quick add. |
| M1-D5 | Activity log location | `platform/activity`, using the same `Module` contract as feature modules (registry also discovers `work_assistant.platform`). Schema `activity`. |
| M1-D6 | What becomes activity | Events opt in by extending `ActivityEvent` (shared kernel) and describing themselves (`kind`, `item`, `summary`). Activity subscribes to that base class, so it never imports feature modules. |
| M1-D7 | Todo links (TOD-FR-05) | M1 links todos to **external** items only (Jira keys, PR/any URLs). Links to tasks, investigations, reviews and study subjects arrive with those modules. |
| M1-D8 | Overdue carry-over (TOD-FR-06) | Per-todo actions in M1 (move to today / reschedule / drop) plus "move all to today". The start-of-day flow (DSH-FR-07) stays in M4. |
| M1-D9 | `@weekday` dates | `@fri` means the **next** Friday after today (never today); `@today`, `@tomorrow` and `@YYYY-MM-DD` also work. No `@` → today. |
| M1-D10 | Delete + undo | Soft delete (`deleted_at`); Undo calls `:restore` within the 5 s toast; a daily job purges deleted todos after 7 days. |

## Slices (one PR each, in order)

| # | Slice | Contents | Requirements | Done when |
|---|-------|----------|--------------|-----------|
| S1.1 | Activity log | Registry discovers `platform/*`; `ActivityEvent` base in shared kernel; `activity` module: `ActivityEntry` (append-only), handler recording every `ActivityEvent`, `GET /activity?from&to&kind`, facade `activity/api.py` (count by kind in a period) for Performance; emits `Activity.ActivityRecorded` | 03 §3 Activity | A test event extending `ActivityEvent` is recorded once (idempotent on replay) and listed by the API |
| S1.2 | Todos backend | `make new-module name=todos`; `Todo` aggregate (status, due date, priority, fractional `order_key`, tags, external links, `version`); **quick-add parser** in the domain (`!high`, `#tag`, `@tomorrow`/`@fri`, Jira keys, PR URLs); use cases: add, edit (`If-Match`), complete/reopen, reschedule, delete/restore, reorder, move overdue to today; views query (today with overdue first, upcoming, overdue, done today); events `TodoAdded/Completed/Reopened/Rescheduled/Deleted` (completed/reopened are `ActivityEvent`s); purge job | TOD-FR-01, 02, 03 (API), 06, NFR-02 | Acceptance: `Review CET-88 !high @tomorrow` → high-priority todo tomorrow linked to CET-88; complete emits `Todos.TodoCompleted` and an activity entry |
| S1.3 | Todos UI | Todos page: quick-add field with a live parse preview, views as tabs, check/uncheck, inline edit, delete with 5 s Undo, drag-and-drop and `⌥↑/↓` reorder, overdue banner with actions; optimistic updates (TanStack Query) and live refresh from SSE | TOD-FR-01..03, 06, NFR-01 | Vitest for parser preview and list logic; e2e: add, complete, undo delete |
| S1.4 | Quick add anywhere | Electron: global shortcut `⌘⇧T` opens a frameless quick-add window; menu bar (tray) icon with todos left today and "Quick add"; both use the same API | TOD-FR-04 | Todo added from the quick-add window shows in the main window immediately |
| S1.5 | Goals backend | `make new-module name=performance`; `Goal` aggregate: `Period` day/week (Monday start)/month in the user's TZ, kind `todos_closed(target)` / `checkbox` / `counter(target)`, optional parent goal (day → week → month), status, `version`; use cases: create, edit, set manual progress, archive; progress of `todos_closed` recomputed from the activity facade on each relevant `Activity.ActivityRecorded` (reopening lowers it); emits `Performance.GoalProgressed`; list by period | PRF-FR-01, 02, 03 | Acceptance: day goal "close 3 todos" reaches 100 % when the 3rd todo is checked and `Performance.GoalProgressed` is emitted |
| S1.6 | Goals UI | Performance page, Goals tab: day / week / month columns for the current period with previous/next navigation, create/edit dialog (kind, target, parent), progress bars, tick/counter controls, roll-up view (children under parent) | PRF-FR-01..03 | e2e: create a "close 2 todos" goal, complete 2 todos, goal shows done |
| S1.7 | Dashboard | `FeatureModule.widgets` contract (`id, title, size, order, component`); dashboard page: header (greeting, date), quick actions bar (New todo `⌘⇧T`, Goals; later sections add theirs), responsive widget grid, each widget in an error boundary (error tile); widgets: **Today's todos** (quick add + top 7, check inline) from Todos, **Today's goals** (+ week/month mini bars) from Performance, **Recent activity** from Activity | DSH-FR-01, 03 (M1 actions), 04, NFR-02 | Acceptance: checking a todo on the dashboard updates the todo and the goal widgets live; a widget that throws shows an error tile |

Stacked PRs as in M0 (each branches from the previous until merged).

## Spec updates in these slices
- 12-roadmap: decisions M1-D1..D10 recorded; note which F1/F6/F7 items moved to later milestones.
- F7: TOD-FR-05 scope for M1 (M1-D7), `@weekday` rule (M1-D9), undo/purge (M1-D10).
- F1: widget contract and "frontend widgets" for M1 (M1-D2).
- 01-architecture: `platform/*` discovered by the registry; `ActivityEvent` (M1-D5, D6).

## Not in M1
"Waiting for you" (needs agents, M2), Active tasks / agents / incidents / reviews / study
widgets (their milestones), start-of-day flow and End day (M4), recurring todos and estimates
(P1), todos MCP tools (M2), dashboard customization and most-used (M8).

## Skills
If the module-shaping steps repeat between Todos and Performance (aggregate + repository +
use cases + router + widget), I'll extend `.claude/skills/new-module` with templates for
them instead of adding a new skill.
