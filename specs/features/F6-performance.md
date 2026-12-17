# F6 — Performance & Goals

Status: Draft · Module: `performance` · Context prefix: `PRF`

## Purpose
Close every day with a clear picture of what I accomplished, understand where time went,
get concrete suggestions to accomplish more tomorrow, and keep day/week/month goals
visible and measurable. Private to me.

## Data sources (read-only)
- Activity log (`platform/activity`): todos completed, tasks status changes, outcomes (PRs
  opened/merged, docs), reviews submitted, investigations progressed, study sessions,
  agent runs and their cost, manual activity entries (meetings, pairing, interruptions).
- Todos through the todos module's `TODOS` facade (the Today list, completed and created in a range).
- GitHub (M4-D4): PRs I merged and opened and reviews I submitted in the day, read-only with
  my `gh` login in `WA_GITHUB_ORGS` (default `goshippo`).
- Optional: calendar (meetings vs focus time), focus sessions.

## Goals
| ID | P | Requirement |
|----|---|-------------|
| PRF-FR-01 | P0 | Create goals for **day / week / month**: title, optional measurable metric (e.g. "merge 3 PRs", "review 5 PRs", "study 2h", "close 10 todos") or manual checkbox; link goals to items (task, subject). |
| PRF-FR-02 | P0 | Metric goals update progress automatically from activity events; manual goals updated by me. |
| PRF-FR-03 | P0 | Goal hierarchy: daily goals can roll up into weekly, weekly into monthly (optional link). |
| PRF-FR-04 | P1 | Templates of recurring goals (e.g. every week "review ≥ 8 PRs"). |

### Goals in M1 (docs/plans/M1-daily-core.md, M1-D3)
- Kinds: **close N todos** (automatic), **checkbox**, **counter** (typed progress, e.g. PRs
  merged until the PR module counts them).
- **Close N todos** counts todos completed in the goal's period (user's timezone) and not
  reopened afterwards in it, from the activity log (`todos.todo_completed` /
  `todos.todo_reopened`); it is recounted on each such entry, and when the goal is created
  (todos already closed count).
- Roll-up (PRF-FR-03) is a link: children are listed under their parent; progress is not
  summed. A counter can pass its target (4/3) and stays achieved. Links from goals to items
  (PRF-FR-01, e.g. a task) arrive with those modules.
- Performance reads the activity log through its own `TodoCompletions` port (an adapter over
  the `ACTIVITY_QUERIES` facade).
- UI: Performance → Goals: Day / Week / Month columns for the day shown (← Today →);
  add or edit a goal in place (title, kind, target, "part of" a longer goal); checkbox goals
  are ticked, counters use −/+, "close N todos" shows "counted from your todos"; a goal
  shows the longer goal it is part of, and a longer goal lists its parts; **archive acts
  at once with a 5 s Undo toast** (S2.9, same toast as todos; ⌘Z too). Undo restores the
  goal once the archive has landed. The intro hint shows only
  when there are no goals at all.
- API: `GET /performance/goals?date=` (day, week, month containing the date + their goals),
  `POST /performance/goals`, `GET|PATCH|DELETE /performance/goals/{id}` (delete archives),
  `POST /performance/goals/{id}:restore` (S2.9: archived → active, emits
  `Performance.GoalRestored`; a "close N todos" goal is recounted from the activity log,
  since todos closed while archived weren't counted; an active goal is returned unchanged),
  `POST /performance/goals/{id}:progress` (`{done}` checkbox, `{progress}` counter).

## End-of-day review
| ID | P | Requirement |
|----|---|-------------|
| PRF-FR-10 | P0 | "End day" (button / `⌘⇧E` / optional reminder at configured time) opens the Daily Review. *(S4.5: the reminder, see "The reminder to close the day")* |
| PRF-FR-11 | P0 | **Day summary** auto-generated: accomplishments grouped by section, outcomes with links, goals hit/missed, todos done vs planned, carried-over items, agent runs and cost. |
| PRF-FR-12 | P0 | I can add reflections: blockers, what went well, energy/mood (1–5, optional), interruptions. |
| PRF-FR-13 | P0 | `day-coach` produces **3–5 concrete, actionable suggestions** for tomorrow with rationale based on data (e.g. "3 reviews waited > 24 h — block 30 min at 10:00 for reviews"; "planned 9 todos, finished 4 — plan max 5"; "2 agent runs failed on missing test setup — add CLAUDE.md test instructions to repo X"). |
| PRF-FR-14 | P0 | Accept suggestions → become tomorrow's todos or goals in one click. Draft tomorrow's plan (top 3 priorities). |
| PRF-FR-15 | P0 | Reviews are stored; history view by day. |
| PRF-FR-16 | P1 | **Weekly & monthly reports**: trends (throughput, review latency, focus vs meetings, goal completion %), highlights; exportable markdown (e.g. for 1:1s / brag doc). |
| PRF-FR-17 | P1 | Insights page with charts: outcomes per day, time per section, goal completion rate, carry-over rate. |
| PRF-FR-18 | P2 | Focus sessions (Pomodoro-like) linked to items; DND during sessions. |

Delivery metrics for a period (PRs, tickets and how complex they were), curated and presented to
someone else, live in **[F8 Impact](F8-impact.md)**; PRF-FR-16 links to it instead of repeating them.

### The day and its summary (S4.1, docs/plans/M4-S4.1-day-summary.md)
- **Work day** 04:00 → 04:00 local (`WA_DAY_STARTS_AT`, M4-D6). The day's record is opened by job
  `performance.open_day` at the boundary, at backend startup, or by the first request for
  today; it keeps the **planned snapshot**: the Today list (overdue included) at that moment
  (M4-D7; S4.4 retakes it when I confirm the start of day). A past day the app has no record
  of answers with status `none`.
- **Summary** (each section answers on its own if another source fails):
  - **Todos**: planned, done of planned, **added** = created in the day and not planned (and
    how many of those were done), total done, **unfinished** = open todos due on or before
    the day (overdue included).
  - **Goals**: the day's goals hit / missed; week and month goals achieved that day.
  - **Tasks**: `tasks.*` activity grouped by task, with PR links.
  - **Agents**: runs, cost, failed runs with their reason.
  - **GitHub**: merged and opened PRs (`merged:` / `created:` searches with the day's exact
    boundaries and offsets) and my reviews (search `reviewed-by:@me -author:@me` updated in the day,
    at most 30 PRs, keeping my approve / changes requested / comment reviews submitted in the
    day). Cached 10 min; `gh` signed out, unreachable or rate-limited → `status:
    "unavailable"` with the reason, and the stats show no number.
- **API**: `GET /performance/days/{date|today}` (a future date → 422),
  `POST /performance/days/today:refresh-github` (skips the cache).

### The daily review page (S4.2, docs/plans/M4-S4.2-daily-review-page.md)
- **Performance tabs** Goals · Daily review · History (`/performance`, `/performance/review/:date?`,
  `/performance/history`). **End day** (dashboard quick action, **⌘⇧E / Ctrl+Shift+E** from
  anywhere) opens today's review.
- **Saved as I type** (M4-D9): reflections (what went well, blockers and interruptions; ≤ 4,000
  characters each), energy 1–5 (optional, click again to clear) and tomorrow's top 3, about a
  second after each change, with a "Saved" hint. Only while the day is open. A stale version
  (412) is resent on top of the newer one: what I typed wins.
- **Not finished** (M4-D3): every unfinished todo (overdue included) moves to tomorrow unless I
  choose *Reschedule…* (Next Monday, or a date after tomorrow) or *Drop*; only explicit choices
  are stored. "Tomorrow" is the next **work** day. *Close the day* asks first only when some
  todos have no choice made.
- **Tomorrow's top 3** (P4): picked from the unfinished todos or typed; a typed one becomes a
  todo for tomorrow when the day closes. Stored on the review; pinned on tomorrow's Today list
  and shown in the start-of-day flow from S4.4.
- **Closing** (P5) applies the choices through the todos module's `TODO_COMMANDS` facade
  (todos done, dropped or deleted since are skipped), creates the typed top-3 todos, keeps the
  summary as it is (the snapshot a closed day shows) and logs `performance.day_closed`
  ("Closed the day: 6 of 9 planned todos, 2 PRs merged"). A closed day can be **reopened until
  the next day closes**; todos already moved stay moved; closing again replaces the snapshot.
- **After closing** (M4-D10): work later in the same work day (todos done, agent runs, PRs
  merged and reviews from GitHub's cache) shows as "N more things after you closed"; History
  counts the todos and runs.
- **History** (PRF-FR-15): one row per recorded day of the month, latest first — status, todos
  done of planned and added, PRs merged and reviews, energy, the first line of what went well,
  after-close count — and month totals (days closed, skipped, % of planned todos done, average
  energy). Closed days come from their snapshot; open and skipped ones are computed live,
  GitHub only for today.
- **API**: `PATCH /performance/days/{date}` (If-Match; 412 when stale), `PUT
  /performance/days/{date}/todos/{todo_id}/choice`, `POST /performance/days/{date}:close|:reopen`,
  `GET /performance/days?month=YYYY-MM`.

### The reminder to close the day (S4.5, docs/plans/M4-S4.5-reminder.md)
- **Asked once** (M4-D5, D16): the start-of-day panel's *Remind me to close the day* step
  (time, default 18:00; seven day toggles, default Mon–Fri; *No reminder*) shows until
  *Start the day* saves an answer; *Skip for today* asks again next time. Changeable in
  **Settings → Performance** (saved as I change it, with "Next: today at 18:00"); Settings
  counts as an answer too. Turning it off keeps the time and days for next time.
- **When it shows**: on my days at my time, if the day is still open (closed or skipped: not
  that day), once per work day — also across a relaunch (`last_shown_on`). A time on or after
  the day start (04:00) belongs to that date; an earlier time (e.g. 01:00) to the night after.
  A **missed time** (Mac asleep, app not running) shows once when the app is back, while the
  day is open and before 04:00 (M4-D14).
- **The notification** (native, from the Electron main process): "Time to close the day" ·
  "6 of 9 planned todos done" (or "Close it to get tomorrow's suggestions" when nothing was
  planned). Click → the window opens on today's Daily review. No snooze or action buttons
  (M4-D15). In e2e runs it's recorded instead of shown.
- **API**: `GET /performance/reminder` → `{enabled, at, weekdays (0 = Monday), answered, day,
  today_closed, next_at, message}` (`next_at` now or earlier = due; `message` only while due);
  `PUT /performance/reminder` `{enabled, at?, weekdays?}` (422: on with no day); `POST
  /performance/reminder:shown` `{day}` (409: already shown that day; 422: reminder off);
  `POST /performance/start` takes `reminder` and the panel returns `reminder_asked`.
- Activity: `performance.reminder_changed` ("Reminder to close the day: 18:00, Mon–Fri" /
  "… turned off"). The day-closed line now reads "Closed the day: 2 of 4 planned todos done,
  plus 1 added" ("3 todos done" when nothing was planned).

![Settings → Performance as built](images/F6-settings-performance.png)

### The start of the day (S4.4, docs/plans/M4-S4.4-start-of-day.md)
- The day record gains `started_at`: set by *Start the day* or *Skip for today* in the
  start-of-day panel (F1 DSH-FR-07). *Start the day* retakes the planned snapshot, so "planned"
  is the Today list when I confirm (M4-D7); skipping keeps the one taken when the day opened.
- Closing a day pins its top 3 (P4) on the next work day's Today list (F7, M4-D12).
- An earlier day left open can be skipped from the panel (M4-D8); History shows it as skipped.

### The day coach (S4.3, docs/plans/M4-S4.3-day-coach.md)
- **Facts first** (M4-D1, C1): rules in `domain/coach.py` find what's worth saying, each fact with
  an id, a sentence and the numbers behind it (the chips):
  `overplanned` (done < 70 % of planned, or 3+ carried over on 3 of the last 5 closed days),
  `reviews_waiting` (review requests for me open > 24 h, from GitHub, PR age), `run_failed`
  (with its reason), `goal_missed` (stronger when missed yesterday too), `carry_over_old`
  (a todo rescheduled 3+ times, counted from the activity log over 60 days), `tomorrow_heavy`
  (5+ todos for tomorrow, more than done today), `no_focus` (my blockers mention
  interruptions, pings, meetings, incidents…), `streak` (everything planned done 3 days running).
  No facts → "Nothing stands out today", no AI run.
- **AI** (`day-coach` profile: Sonnet, no workspace, no tools, no MCP, $0.08 a run, C3) gets only
  the facts, the counts, my unfinished todos' titles, tomorrow's todo count and my reflections
  as JSON, and returns 3–5 suggestions. A suggestion that cites no fact of the day is dropped
  (PRF-NFR-02); none left → rules.
- **When** (C4): the first time I open an open day's review, and on *Regenerate* — at most
  **3 runs and $0.20 a day** (a run is allowed only if another $0.08 still fits). *Regenerate*
  and *Close the day* first save what I'm typing, so the coach reads my latest reflections.
- **Rules fallback** (PRF-NFR-01): AI off or unavailable, over the cap, the run failing or
  taking over 10 minutes, or an unusable answer → one suggestion per fact, strongest first, with
  the reason shown ("AI is unavailable…, so these come from rules").
- New suggestions replace the open ones; added and dismissed ones stay. **Add** makes a todo for
  the next work day (with its priority) or a goal (a day goal for tomorrow, or the week's goal),
  and shows what it made ("Todo for Thursday", "Goal for the week of Dec 21"); it is logged as
  `performance.suggestion_added`. **Dismiss** hides one; an added one can't be dismissed. Only
  while the day is open.
- Day-coach runs are agent runs (shown in Agents, counted in the budget) but left out of the
  day summary's Agents section (C2). History shows "1 of 4 added".
- **API**: `POST /performance/days/{date}/coach:run`, `POST
  /performance/days/{date}/suggestions/{id}:add|:dismiss`; the day gains `facts`,
  `suggestions`, `coach`, `coach_runs_left`.

## Non-functional
- PRF-NFR-01: Works without LLM (heuristic suggestions) if the user disables AI for this module.
- PRF-NFR-02: Suggestions must reference the data they are based on (no generic advice).
- PRF-NFR-03: All data local; never shared (SEC-NFR-08).

## Acceptance criteria
- **Given** I completed 4 todos, merged 1 PR and submitted 2 reviews today **when** I end the
  day **then** the summary lists all of them with links, and goal "review 2 PRs" is shown as hit.
- **Given** the coach suggests an action **when** I accept it **then** a todo for tomorrow is
  created and shown in the next start-of-day flow.
- **Given** a weekly goal "merge 3 PRs" **when** the 3rd PR merges **then** progress shows
  100 % and `Performance.GoalProgressed` is emitted.

## Design preview (M4)
Design for M4, updated in S4.0 (2026-12-16) after the plan's decisions (`docs/plans/M4-end-of-day.md`, M4-D1…D8, P1…P5): sample data, the app's current look (zinc + indigo, system font). The requirements above win where they differ; the slice that builds each page updates this preview. Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner), row "M4 · End of day".

**Daily review** — Performance tabs Goals · Daily review · History (P1); the day's status (open until 04:00, M4-D6); stats with planned vs added todos (M4-D7) and GitHub PRs and reviews (M4-D4); what I did by section with links; **Not finished** with Move to tomorrow / Reschedule… / Drop, applied on close (M4-D3); reflections and energy; the day coach with Regenerate, cost and the facts behind each suggestion, adding a todo for tomorrow or a goal (M4-D1, P2, P3); tomorrow's top 3 (P4); Close the day with what it will apply (P5) (PRF-FR-10 to 15).

![Daily review (end of day)](images/F6-daily-review.png)

As built (S4.2, with the day coach from S4.3):

![Daily review as built](images/F6-daily-review-as-built.png)

**Start of day** — opens on the first open of the day (M4-D2): yesterday's top 3 and the suggestions I added, overdue todos to move to today (TOD-FR-06), today's todos against my goal (the planned snapshot, M4-D7), today's goals to confirm, and the one-time reminder step (M4-D5) (DSH-FR-07).

![Start of day](images/F6-start-of-day.png)

**Start of day, yesterday not closed** — Close it now or Skip it (M4-D8).

![Start of day, yesterday not closed](images/F6-start-of-day-unclosed.png)

As built (S4.4, with the S4.5 reminder step; details in F1 "Start of day"):

![Start of day as built](images/F6-start-of-day-as-built.png)

**History** — one row per day: status (open, closed, skipped), todos, what was delivered, suggestions added, energy and what went well; month totals (PRF-FR-15).

![History](images/F6-history.png)

As built in S4.2:

![History as built](images/F6-history-as-built.png)
