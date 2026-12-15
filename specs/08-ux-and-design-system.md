# 08 — UX & Design System

Status: Draft

## Layout
```
┌─────┬──────────────────────────────────────────────┬──────────────┐
│ Nav │  Page header (title · breadcrumbs · actions)  │ Right panel  │
│     ├──────────────────────────────────────────────┤ (contextual: │
│ ⌂   │                                              │ agent run    │
│ ☑   │               Main content                   │ live log,    │
│ ⚙︎  │                                              │ approvals,   │
│ 🐞  │                                              │ details)     │
│ ⎇   │                                              │              │
│ 📚  │                                              │              │
│ 📈  │                                              │              │
├─────┴──────────────────────────────────────────────┴──────────────┤
│ Status bar: running agents · waiting approvals · backend/DB status │
└────────────────────────────────────────────────────────────────────┘
```
Nav order: Dashboard, Todos, Tasks, Incidents, Reviews, Study, Performance, Settings.

## Keyboard-first
| Shortcut | Action |
|----------|--------|
| `⌘K` | Command palette (navigate, search everything, run commands) |
| `⌘1…⌘7` | Jump to section (Dashboard, Todos, Tasks, Incidents, Reviews, Study, Performance) |
| `⌘,` | Settings |
| `⌘⇧T` (global) | Quick-add todo from anywhere (even app in background) |
| `⌘N` | New item in current section (Tasks and the dashboard: New task, M3-D13) |
| `⌘⇧A` | Open "Waiting for you" (approvals) |
| `⌘⇧E` | End-of-day review |

## Principles
- Dark & light themes, follow OS. Dense but readable (engineer tool).
- Every list: filter bar, keyboard navigation (j/k), multi-select.
- Agent output rendered as markdown with collapsible tool calls; diffs in a diff viewer.
- Empty states explain the section and offer the primary action.
- Notifications: native OS notifications for approvals, finished runs, review requests,
  configurable per type; Do-Not-Disturb during focus sessions.
- Tray icon with counters (todos left today, approvals waiting) and quick add.
- Accessibility: WCAG AA contrast, all actions reachable by keyboard, ARIA via Radix.
- Weeks start on **Monday** (goals, week views); dates are in my timezone.
- Destructive actions without an Undo ask for a second click on the same spot ("Remove" →
  "Remove <name>" / "Keep").
