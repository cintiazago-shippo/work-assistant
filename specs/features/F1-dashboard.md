# F1 — Dashboard

Status: Draft · Module: `dashboard` · Context prefix: `DSH`

## Purpose
The home screen. In one glance: what to do now, what is waiting for me, what agents are
doing, and how the day/week is going. Everything used most is **one click or one shortcut**
away.

## Layout (default)
```
┌ Greeting · date · "Start day" / "End day" button · focus timer ───────────────┐
├─────────────────────────┬──────────────────────────┬──────────────────────────┤
│ TODAY'S TODOS (F7)      │ WAITING FOR YOU          │ TODAY'S GOALS (F6)       │
│ quick add · top 7       │ approvals · review reqs  │ progress bars            │
│                         │ · mentions               │ week/month mini          │
├─────────────────────────┼──────────────────────────┼──────────────────────────┤
│ ACTIVE TASKS (F3)       │ RUNNING AGENTS           │ INCIDENTS (F2)           │
│ status · next step ·    │ live status, cost,       │ open/active, severity,   │
│ linked PRs + CI status  │ jump to log              │ on-call badge            │
├─────────────────────────┴──────────────────────────┼──────────────────────────┤
│ REVIEW QUEUE (F4) oldest first, size, wait time    │ STUDY: continue reading  │
└────────────────────────────────────────────────────┴──────────────────────────┘
```

## Functional requirements
| ID | P | Requirement |
|----|---|-------------|
| DSH-FR-01 | P0 | Show widgets contributed by modules (`WidgetProvider`) in a responsive grid. |
| DSH-FR-02 | P0 | "Waiting for you" aggregates: pending agent approvals, review requests assigned to me, agent runs finished and not yet reviewed. Count also shown in status bar & tray. |
| DSH-FR-03 | P0 | Quick actions bar: New todo, New task (from Jira key), New investigation, Review next PR, New study subject, End day. Each has a shortcut, except *Review next PR* (S5.2-D1: a button only). |
| DSH-FR-04 | P0 | Widgets update live via SSE events (no manual refresh). |
| DSH-FR-05 | P1 | User can reorder, hide/show and resize widgets; layout persisted. |
| DSH-FR-06 | P1 | "Most used" ranking: the app tracks navigation/actions (locally) and promotes the user's top 5 items/actions into a "Pinned & frequent" strip. Users can pin manually. |
| DSH-FR-07 | P1 | Start-of-day flow: shows yesterday's suggestions + plan for today, carries over unfinished todos (with confirmation), asks to confirm today's goals. |
| DSH-FR-08 | P2 | Calendar strip with today's meetings and free focus blocks. |

## Non-functional
- DSH-NFR-01: Dashboard API `GET /dashboard` responds < 300 ms using cached/synced data;
  external data shows "last synced" time and never blocks rendering.
- DSH-NFR-02: A failing widget provider renders an error tile, not a broken page.

## Acceptance criteria
- **Given** two agent runs waiting for approval **when** I open the dashboard **then**
  "Waiting for you" shows 2 and clicking an item opens the approval card.
- **Given** I press `⌘⇧T` while another app is focused **then** a quick-add todo window
  appears and the new todo shows on the dashboard immediately.
- **Given** a new module registers a widget **then** it appears on the dashboard without
  changing dashboard module code.

## M1 (docs/plans/M1-daily-core.md)
- Widgets come from `FeatureModule.widgets` (`id, title, order, span, link, component`);
  each fetches its own module API (M1-D2) and refreshes with its module's live events.
  Each is wrapped in an error boundary: a failing widget shows "Could not show this" with
  *Try again* (DSH-NFR-02).
- M1 widgets: **Today's todos** (quick add, top 7 checkable in place, "+N more"),
  **Today's goals** (day goals with progress, week/month "n/m achieved"), **Recent
  activity** (last 8 activity entries; owned by the dashboard).
- Quick actions come from `FeatureModule.quickActions`: *New todo ⌘⇧T* (opens the
  quick-add window), *Add goal*. Others arrive with their sections; "Waiting for you" with
  agents (M2); Start/End day in M4. **End day ⌘⇧E** (S4.2) opens today's Daily review.
  **Start day** (S4.4, first in the bar, no shortcut) opens the start-of-day panel at any time;
  starting again retakes the planned snapshot.
- M3 (S3.3): **Active tasks** widget (order 20; tasks in planning, in progress or in review,
  latest first, top 5; key, title and status line; "View all" → the board) and the quick
  action **New task ⌘N / Ctrl+N**, which opens the New task dialog on the dashboard
  (M3-D13).
- M3 (S3.4): modules can add items to **Waiting for you** (`FeatureModule.waitingItems`:
  components that render their own list items next to the agent approvals). Tasks adds
  "Plan ready to approve · CET-88" (plans proposed and not approved, task open, no planner
  working), linking to the task. "Nothing is waiting for you" shows only when no approval
  and no module item is listed. Active tasks uses the task's line ("Planning · Plan ready:
  approve").

- M5 (S5.2): **Review queue** widget (order 30, top 5 by score) and *Review next PR* (no
  shortcut; disabled when nothing waits). **Waiting for you** gains the top 3 review requests
  and "+N more reviews". See F4 "Reviews page and dashboard".
- M6 (S6.4): **Incidents** widget (order 25; open, investigating or mitigated investigations by
  severity, then latest change; top 5; "N open", *All investigations*; empty "No open
  investigations.") and **Investigation ready** in Waiting for you ("<title> · N hypotheses to
  review", top 3, "+N more ready"). See F2 "Status, fix task and dashboard".

## Start of day (DSH-FR-07, S4.4, docs/plans/M4-S4.4-start-of-day.md)
- **When** (M4-D2, D11): a dialog over whatever page is open, on launch and the first time the
  window is focused, clicked or typed in after the day boundary (`next_boundary`, 04:00), until
  I *Start the day* or *Skip for today*: once a day (`started_at` on the day record). **Esc**
  (and clicking outside) = *Skip for today*; Esc inside *Add a goal* only closes that field.
  Focus starts on *Start the day*.
- **Yesterday not closed** (M4-D8): the latest earlier open day (last 14 days) comes first, with
  its counts, *Close {weekday} now* (opens that day's review; the panel comes back when I leave
  the review, if the day still isn't started) and *Skip it* (status skipped). Older open days are
  skipped when the panel loads.
- **The plan** (shown after that): yesterday = the latest closed day in the last 14 days: its
  top 3 (done ones struck through), the suggestions I added and what they made, *Open
  yesterday's review*; **Overdue · move to today?** (open todos due before today; due on the
  previous day ticked, older unticked, M4-D13; *Untick all*); **Today's todos · N** (today's
  plus the ticked overdue) with where they come from (top 3, moved from yesterday, suggestions,
  due today; each todo counted once in that order) and, when a kept or new goal reads "Plan at
  most N", "7 planned, and your goal says at most 6. *Move one to tomorrow*" (opens Todos; the
  panel comes back after); **Today's goals** (unticking removes the goal when I start; *+ Add a
  goal*: title, optional target → counter, else checkbox); the footer line ("Moves 2 todos to
  today and confirms 3 goals").
- *Start the day* moves the ticked todos to today, archives the unticked goals, adds the new ones
  as day goals, then **retakes the planned snapshot** (M4-D7) and logs
  `performance.day_started` ("Started the day: 7 todos planned"). *Skip for today* keeps the
  snapshot taken when the day opened (logged with `skipped: true`).
- The greeting has no name (the app has no name setting).
- **Reminder step** (S4.5, M4-D16): *Remind me to close the day* shows until answered; the
  answer goes with *Start the day* (`reminder` in the body) and the footer adds "reminds you at
  18:00 on weekdays". *Start the day* is disabled while the reminder is on with no day picked.
  Details: F6 "The reminder to close the day".
- **API**: `GET /performance/start` (the panel: `due`, `started_at`, `next_boundary`,
  `unclosed`, `yesterday`, `overdue`, `today_count`, `sources`, `goals`, `plan_limit`,
  `top3_today`), `POST /performance/start` `{move, remove_goals, add_goals: [{title, target?}]}`
  (422 when today is closed), `POST /performance/start:skip`, `POST
  /performance/days/{date}:skip` (204; an earlier open day only, else 422/409).

## Design notes
- Dashboard module is a **read-only composition** (BFF): it calls module facades/widget
  providers; it owns only the layout preferences and usage stats.

## Design preview (M3–M7)
Design demo (2026-12-14) of the dashboard once every section is built: sample data, the
app's current look (zinc + indigo, system font). The requirements above win where they
differ; each section's slice that adds its widget updates this preview. The shortcuts on the
quick actions ⌘I, ⌘R and ⌘⇧S are proposals, not decisions yet (⌘N for New task was decided in
S3.3, M3-D13). Source:
[design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner).

**Dashboard** — Greeting with the day's state; quick actions with shortcuts and End day
(DSH-FR-03); Today's todos, Waiting for you (agent approvals, review requests, finished
runs; DSH-FR-02) and Today's goals; Active tasks with their next step, Running agents with
cost, Incidents with an on-call badge; the review queue and "continue reading" from Study,
following the default layout above (DSH-FR-01).

![Dashboard](images/F1-dashboard.png)

