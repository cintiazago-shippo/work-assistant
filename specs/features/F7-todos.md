# F7 — Todos

Status: Draft · Module: `todos` · Context prefix: `TOD`

## Purpose
A simple, fast list of things to do today. Zero friction to add, check and reorder.
Deliberately **not** a project manager (that's Tasks).

## Functional requirements
| ID | P | Requirement |
|----|---|-------------|
| TOD-FR-01 | P0 | Quick add with a single text field; inline syntax: `!high`, `#tag`, `@tomorrow` / `@fri`, and pasted Jira keys / PR URLs become links. |
| TOD-FR-02 | P0 | Views: **Today** (default), Upcoming, Overdue, Done (today). |
| TOD-FR-03 | P0 | Check/uncheck, edit inline, delete with undo (5 s), drag & drop reorder (keyboard too: `⌥↑/↓`). |
| TOD-FR-04 | P0 | Global quick-add shortcut `⌘⇧T` and tray quick add. |
| TOD-FR-05 | P0 | Link a todo to any work item (task, investigation, PR review, study subject); clicking opens it. |
| TOD-FR-06 | P0 | Overdue todos are shown at the top of Today with a "move to today / reschedule / drop" action; start-of-day flow offers bulk carry-over. |
| TOD-FR-07 | P1 | Recurring todos (daily/weekdays/weekly). |
| TOD-FR-08 | P1 | Optional time estimate; Today header shows "planned time vs available". |
| TOD-FR-09 | P1 | Available via the app's MCP server (`todos_add`, `todos_list`, `todos_complete`) so Claude Code can add/check todos. |

## Behaviour details (M1, docs/plans/M1-daily-core.md)
- **Quick-add syntax**: `!low|!med|!medium|!high|!urgent`; `#tag` (lowercase, max 10);
  `@today`, `@tomorrow`/`@tmr`, `@mon`…`@sun` (or full names) = the *next* such day, never
  today; `@YYYY-MM-DD` (not in the past). No `@`: today. Unknown `!x`/`@x` stay in the title.
- **Links** stay in the title: Jira keys (`CET-88` → `<jira_base_url>/browse/CET-88`,
  `WA_JIRA_BASE_URL`, default `https://shippo.atlassian.net`), GitHub PRs (`org/repo#42`;
  a PR URL is shortened to that), Jira issue URLs (shortened to the key), other URLs.
  Standards that look like keys (`UTF-8`, `SHA-256`, `RFC-…`) are not linked. Editing the
  title finds the links again.
- **Drop** sets status `dropped` (a done todo is reopened before it can be dropped);
  **delete** is soft (Undo = `:restore`; purged after 7 days). Undo waits for the delete to
  land before restoring, so a quick Undo can't lose the race.
- **Order**: fractional order keys computed by the server from the neighbours I drop between;
  if they changed meanwhile it answers `409 TODO_LIST_CHANGED` and the list reloads.
- **Events**: every change emits an event (the quick-add window and the dashboard refresh
  live); only added / completed / reopened / dropped / rescheduled go to the activity log.
- **TOD-FR-05 in M1**: external links only; links to app items arrive with those modules.
- **TOD-FR-03 edit row (S2.9)**: title, priority, due date, **tags** (one field, separated
  by spaces or commas, `#` optional, lowercased, no repeats, at most 10 — Save is disabled
  above that) and **notes** (multi-line, up to 10 000 characters; emptying them clears
  them). Enter saves from a one-line field; in Notes, Enter adds a line and ⌘Enter saves;
  Esc cancels. Only changed fields are sent. A todo with notes shows a notes icon (hover
  shows the text, click opens the edit row). Done todos aren't editable.
- **Keyboard reorder focus (S2.9)**: after `⌥↑/↓` the moved todo keeps the focus (found by
  id once the list re-renders, once only, so a later live refresh doesn't take the focus).
- **TOD-FR-09 (S2.8, M2-D18)**: `todos_add` uses the same quick-add syntax and links;
  `todos_list` the same views; `todos_complete` takes an id or a part of the title that
  matches exactly one open todo. Todos added this way have `source = mcp` and the row shows
  "via Claude Code". Details in 04 §7.
- **Keyboard** (Todos page): `⌘N` focuses quick add; in the list ↑/↓ or j/k move, Space/x
  checks, Enter/e edits (title, priority, date — tags and notes are changed by retyping
  them, e.g. `#tag`), Delete removes with Undo (also `⌘Z`),
  `⌥↑/⌥↓` reorders. Drag and drop and reordering stay within the same due date.
- **Quick add anywhere (TOD-FR-04)**: `⌘⇧T` (`WA_QUICK_ADD_SHORTCUT` overrides it) toggles
  a small always-on-top window over any app; Enter adds and closes, Esc clears then closes,
  clicking elsewhere closes. If another app owns the shortcut, the menu bar still works.
  Menu bar icon: todos left today (today + overdue) next to the icon on macOS and in the
  tooltip; menu: Quick Add Todo…, Open Work Assistant, Quit. ⚠️ `⌘⇧T` is also Chrome's
  "reopen closed tab": while the app runs, the global shortcut takes it from every app
  (kept on purpose; change it with the setting above).
- **API**: `GET /todos?view=today|upcoming|overdue|done`, `POST /todos` `{text}`,
  `POST /todos:parse` (preview), `GET /todos/summary`, `PATCH /todos/{id}` (If-Match),
  `DELETE /todos/{id}`, `POST /todos/{id}:complete|:reopen|:drop|:restore|:move`
  (`{after_id, before_id}`), `POST /todos:move-overdue-to-today`.
- **Facade** `TODOS` (`api.py`, S4.1) for other modules, read-only: `today_list(day)` (open
  todos due on or before the day), `completed_between`, `created_between` (not deleted).
- **Facade** `TODO_COMMANDS` (S4.2), used when the daily review closes the day:
  `reschedule(ids, due)` (not before today), `drop(ids)` (open todos only; others are
  skipped and reported), `add(title, due, priority)` (the title as typed, no quick-add parsing; the day coach's
  *Add*, S4.3), `pin(ids, day)` (S4.4: open todos, at most 3, in order; unpins that day's
  others).
- **Top 3** (S4.4, M4-D12): closing a day pins its top-3 todos on the next work day
  (`pinned_on`, `pin_rank` 1–3). On that day's **Today** list they come first, in top-3 order,
  with a **Top 3** mark (`top3_rank` in the API, null on other days and views). The pin is
  cleared when the todo is done, dropped or rescheduled.
- **TOD-FR-06 bulk carry-over (S4.4)**: the start-of-day panel lists overdue todos with
  checkboxes (due on the previous work day ticked, older unticked) and moves the ticked ones to
  today when I start the day (F1 DSH-FR-07).

## Non-functional
- TOD-NFR-01: Add/check feels instant (optimistic UI, < 50 ms perceived).
- TOD-NFR-02: Works fully offline / without any integration configured.

## Acceptance criteria
- **Given** I type `Review CET-88 !high @tomorrow` **then** a high-priority todo for tomorrow
  is created with a Jira link to CET-88.
- **Given** I check a todo **then** it moves to Done, `Todos.TodoCompleted` is emitted and
  the Dashboard and today's goals update live.
- **Given** I delete a todo and press Undo within 5 s **then** it is restored at its position.
