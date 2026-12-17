# Plan — M4 End of day

Status: **Done** (2026-12-17, PRs #57–#63; approved 2026-12-16 with proposals P1–P5) · Milestone: M4 (specs/12-roadmap.md)

Goal: close every day with a clear picture of what I did, get concrete suggestions for
tomorrow, and start the next day from them. Exit criterion from the roadmap: *close the day
and get actionable suggestions*.

Specs: F6 Performance (PRF-FR-10 to 15, PRF-NFR-01 to 03), F1 (DSH-FR-03 "End day",
DSH-FR-07 start-of-day flow), F7 (TOD-FR-06 bulk carry-over), 04 (`day-coach` profile),
07 (SEC-NFR-08, 14). Design preview: F6 "Design preview (M4)".

## Your answers (2026-12-16)
| # | Topic | Decision |
|---|-------|----------|
| M4-D1 | Day coach | **Rules find the facts, AI writes the suggestions**: rules over the day's data (reviews waiting, carry-over, todos planned vs done, failed agent runs, goals missed…) produce facts; the `day-coach` profile (**Sonnet, capped at $0.20 a day**) turns them into 3–5 suggestions, each citing its facts (PRF-NFR-02). AI off, over budget or failing → **rule-based suggestions** from templates (PRF-NFR-01). |
| M4-D2 | Start of day | Opens **by itself on the first open of the day** (after the day boundary), once per day, skippable; also from the dashboard. |
| M4-D3 | Unfinished todos | **The review lists them**: *Move to tomorrow* (ticked by default), *Reschedule…* or *Drop*; **Close the day** applies the choices. |
| M4-D4 | GitHub in the summary | **Yes, read-only with my `gh` login, goshippo org**: PRs I authored that merged that day and reviews I submitted that day, with links, under "What you did". Setting `WA_GITHUB_ORGS` (default `goshippo`, shared with M3.5-D8). |
| M4-D5 | Reminder | A native notification **at a time and on days I set**, asked **once in the first start-of-day flow** ("Remind me to close the day at 18:00 on Mon–Fri" or No reminder); changeable in **Settings → Performance**. No reminder once the day is closed. |
| M4-D6 | Day boundary | A day runs **04:00 to 04:00** in my timezone (`WA_TIMEZONE`): work until 2 am counts for the day before. Setting `WA_DAY_STARTS_AT` (default `04:00`). |
| M4-D7 | "Planned" | **A snapshot of the Today list** (today's and overdue todos) when the start-of-day flow is confirmed, or at the first open if it's skipped. Todos added later count as "added during the day". |
| M4-D8 | A day not closed | The next start-of-day flow says **"Yesterday wasn't closed"** with *Close it now* (summary and coach, reflections optional) or *Skip* (stored as skipped in history). Only the latest unclosed day is offered; older ones are skipped. |

## Proposals (not in your answers — tell me if you want them different)
- **P1 — Where it lives**: Performance gets tabs **Goals · Daily review · History**. *End day*
  (dashboard button, ⌘⇧E, the notification) opens Daily review for the current day.
- **P2 — When the coach runs**: when the review opens (so suggestions are ready while I write
  reflections), again on *Regenerate* (at most 3 runs a day, inside the $0.20 cap). It gets
  the facts, my reflections if written, the summary counts and tomorrow's due todos and
  goals; no repos, no tools.
- **P3 — Suggestion kinds**: each suggestion is a **todo for tomorrow** (with priority) or a
  **goal** (day / week), with *Add* and *Dismiss*; accepted ones are marked on the review and
  shown in the next start-of-day flow.
- **P4 — Tomorrow's top 3**: picked from tomorrow's todos (drag to order) or typed; stored on
  the review, pinned at the top of tomorrow's Today list and shown in the start-of-day flow.
- **P5 — Closing**: *Close the day* applies the todo choices, stores the review (summary
  snapshot, reflections, energy, suggestions, top 3) and logs "Closed the day". A closed day
  can be reopened until the next day closes (to fix reflections); the summary stays as it was.

## Slices (one PR each)
| Slice | What | Requirements | Done when |
|-------|------|--------------|-----------|
| S4.0 ✅ #58 | **Design**: update the Daily review board (unfinished todos, GitHub items, history) and add the **start-of-day** panel (unclosed yesterday, suggestions accepted, carry-over, goals, reminder step), images in F6 — reviewed with you before code | F6, F1 | You approve the design |
| S4.1 ✅ #59 | **Day model and summary**: day boundary, `DailyReview` aggregate (open / closed / skipped), planned snapshot, summary query from the activity log, todos, goals, tasks, agent runs and GitHub (new gateway search calls, reused by M3.5), API | PRF-FR-11, 15 (store) | `GET /performance/days/{date}` returns the day's summary with links |
| S4.2 ✅ #60 | **Daily review page**: Performance tabs, End day (button, ⌘⇧E), summary by section, unfinished todos choices, reflections + energy, top 3, Close the day, reopen, History by day | PRF-FR-10, 12, 14 (top 3), 15 | I close a day from the page and see it in History |
| S4.3 ✅ #61 | **Day coach**: fact rules, `day-coach` profile (structured output, Sonnet, $0.20/day), rule-based fallback, Regenerate, Add as todo / goal, Dismiss | PRF-FR-13, 14, NFR-01, 02 | 3–5 suggestions citing their data; Add makes tomorrow's todo |
| S4.4 ✅ #62 | **Start-of-day flow**: first open after 04:00, unclosed yesterday (close now / skip), yesterday's accepted suggestions and top 3, bulk carry-over with confirmation, confirm today's goals, planned snapshot | DSH-FR-07, TOD-FR-06 | Opening the app in the morning walks me through the day's start |
| S4.5 ✅ #63 | **Reminder**: the one-time step in the start-of-day flow, Settings → Performance, native notification (click opens Daily review), none once closed | PRF-FR-10 (reminder) | The notification shows at my time and opens the review |
| — | Close the milestone (`finish-milestone`) | | READMEs, roadmap (`docs/close-m4`) |

## Design (S4.0, 2026-12-16)
Boards on the design canvas (row "M4 · End of day"), previews in
[F6](../../specs/features/F6-performance.md#design-preview-m4): Daily review (updated), Start of
day, Start of day with yesterday not closed, and History. Approved by you on 2026-12-16.
Details the decisions above didn't fix, shown in the design:
- The review header shows the day's status ("Open · the day ends at 04:00").
- Each suggestion shows the facts it rests on as small chips; an added one shows "✓ Day goal for Thursday".
- Close the day says what it will apply ("2 todos move to tomorrow · 1 dropped").
- The start-of-day panel warns when today's todos exceed a "plan at most N" goal and offers to move one.
- History has month totals: days closed and skipped, % of planned todos done, suggestions added, average energy.

## Architecture
- All in the existing **`performance`** module: `DailyReview` aggregate (date, status,
  planned snapshot, summary snapshot at close, reflections, energy, suggestions with their
  facts and state, top 3, reopened flag), events `Performance.DayClosed`,
  `Performance.DaySkipped`, `Performance.SuggestionAccepted`.
- Reads only through facades: todos (`api.py`: views, move/reschedule/drop by the user's
  choice), tasks and agent runs (activity log + `AGENT_RUNS`), `GITHUB` (new search calls:
  merged PRs by me, reviews by me, in a time range). **Nothing written to GitHub or Jira.**
- `day-coach` profile (YAML, read-only, no workspace, `output_schema` for suggestions) via
  `AgentRunnerPort`; cost counts toward the daily agent budget.
- Desktop: performance module page tabs; start-of-day panel in `src/app` (opened by the
  shell on the first open of the day); notifications from the Electron main process,
  scheduled from the backend's reminder settings.

## Risks
- **GitHub search rate limit** (30/min): one search per kind per day, cached for 10 min.
- **Timezone edges** (travel, DST): the boundary uses `WA_TIMEZONE` at the time of the event;
  tests cover DST nights.
- **Coach quality**: every suggestion must cite facts; rules decide what's worth saying, the
  model only words it and ranks it.
