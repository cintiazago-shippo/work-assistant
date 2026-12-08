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

## Non-functional
- TOD-NFR-01: Add/check feels instant (optimistic UI, < 50 ms perceived).
- TOD-NFR-02: Works fully offline / without any integration configured.

## Acceptance criteria
- **Given** I type `Review CET-88 !high @tomorrow` **then** a high-priority todo for tomorrow
  is created with a Jira link to CET-88.
- **Given** I check a todo **then** it moves to Done, `Todos.TodoCompleted` is emitted and
  the Dashboard and today's goals update live.
- **Given** I delete a todo and press Undo within 5 s **then** it is restored at its position.
