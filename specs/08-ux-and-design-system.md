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

**Right panel** (as built in S3.5): the header button opens and closes it. A page puts its
details there with `<DetailsPanel>` (`src/shared/ui/DetailsPanel.tsx`, a portal into the
panel); while a page shows something the panel opens (22 rem wide), otherwise it says what
appears there. First user: the task's Progress tab (a step's live log, approvals, follow-up).

## Keyboard-first
| Shortcut | Action |
|----------|--------|
| `⌘K` | Command palette (navigate, search everything, run commands) |
| `⌘1…⌘7` | Jump to section (Dashboard, Todos, Tasks, Incidents, Reviews, Study, Performance) |
| `⌘9` | Impact (F8, M3.5-D3): tabs Overview · By epic · By complexity · Reviews; a delivery opens in the right panel, Esc closes it |
| `⌘⇧P` | On the Impact page: present the period (S3.5.5, IMP-FR-20) — → / Space / PageDown next, ← / PageUp back, Home / End, Esc leaves. *Export .pptx* next to *Present* saves the same slides (S3.5.6, IMP-FR-21) |
| `⌘,` | Settings |
| `⌘⇧T` (global) | Quick-add todo from anywhere (even app in background) |
| `⌘N` | New item in current section (Tasks and the dashboard: New task, M3-D13; Incidents: New investigation, S6.1) |
| `⌘⇧A` | Open "Waiting for you" (approvals) |
| `⌘⇧E` | End-of-day review |
| `j` / `k`, `Enter`, `s`, `⌥↑` / `⌥↓` | Reviews: next / previous row, open the review page, snooze, move it up / down (S5.2, S5.4) |
| `n` / `p`, `a`, `c`, `]` / `[`, `Esc` | Review page: next / previous open finding, accept it, comment where it is, next / previous file, back to the queue (S5.4; nothing while typing, `Esc` in a comment box leaves the box); `⌘Enter` opens *Post review…* (S5.5; it never posts: only the preview's button does) |
| `Esc` (start-of-day panel) | Skip for today (F1 DSH-FR-07) |

## Principles
- Dark & light themes, follow OS. Dense but readable (engineer tool).
- Every list: filter bar, keyboard navigation (j/k), multi-select.
- Agent output rendered as markdown with collapsible tool calls; diffs in a diff viewer.
- Empty states explain the section and offer the primary action.
- Notifications: native OS notifications for approvals, finished runs, review requests,
  configurable per type; Do-Not-Disturb during focus sessions. Built so far: agent approvals
  (renderer, S2.3) and the **reminder to close the day** (Electron main process, so it shows
  while the window is closed; click opens today's Daily review; S4.5).
- Tray icon with counters (todos left today, approvals waiting) and quick add.
- Accessibility: WCAG AA contrast, all actions reachable by keyboard, ARIA via Radix.
- Weeks start on **Monday** (goals, week views); dates are in my timezone.
- Destructive actions without an Undo ask for a second click on the same spot ("Remove" →
  "Remove <name>" / "Keep").
