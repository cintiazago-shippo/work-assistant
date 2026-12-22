# 03 — Domain Model

Status: Draft

## 1. Bounded contexts (context map)

```
                    ┌──────────────┐
                    │  Dashboard   │  (read-only composition / BFF)
                    └──────▲───────┘
        widgets/queries via module facades + events
 ┌────────┬────────┬───────┴──┬─────────┬──────────┬──────────┐
 │ Todos  │ Tasks  │Incidents │ Reviews │  Study   │Performance│
 └───┬────┴───┬────┴────┬─────┴────┬────┴────┬─────┴────▲─────┘
     │        │ uses    │ uses     │ uses    │ uses     │ consumes
     │        ▼         ▼          ▼         ▼          │ ActivityRecorded
     │   ┌─────────────────────────────────────────┐    │
     │   │ Platform: Agents · MCP hub · Integrations│    │
     │   └─────────────────────────────────────────┘    │
     └──────────────── domain events ──▶ Activity log ──┘
```

- **Shared kernel**: ids, `WorkItemRef`, `ExternalRef`, `Outcome`, time/period value objects,
  `DomainEvent` base. Kept deliberately small.
- **Platform contexts** (Agents, Integrations, Activity) are *capabilities* used by
  feature modules; they know nothing about features.
- **Performance** is downstream of everyone: it only consumes `ActivityRecorded` events
  and module facades. It never calls into features to change them.

## 2. Shared kernel

| Type | Kind | Description |
|------|------|-------------|
| `EntityId` (UUIDv7) | VO | Time-sortable ids for all aggregates |
| `ExternalRef` | VO | `{system: jira|github|slack|sentry|newrelic|incidentio|url, key, url}` e.g. Jira `CET-123`, PR `org/repo#42` |
| `WorkItemRef` | VO | Polymorphic pointer to any item in the app: `{module, type, id}` — used by todos, activity, links |
| `Outcome` | Entity (owned) | Result of work: `{kind: pull_request|document|summary|commit|comment|report|other, title, ref: ExternalRef?, content_md?, created_at}` |
| `Priority` | VO | `low|medium|high|urgent` |
| `Period` | VO | `{kind: day|week|month, start, end}` in user TZ |
| `Tag` | VO | free text label, normalized lowercase |

## 3. Aggregates per context

### Todos (F7)
- **Todo** (AR): `id, title, notes?, status(open|done|dropped), due_date(day), priority,
  order_key (fractional index, C collation), links: [ExternalRef] (found in the title),
  link: WorkItemRef? (when Tasks/Reviews/... exist), tags, completed_at, deleted_at,
  source? (null: typed in the app; `mcp`: added through the app's MCP server, M2-D18),
  pinned_on? (day), pin_rank? (1-3)` — the top-3 pin (S4.4, M4-D12), cleared by complete,
  drop and reschedule.
  `TodoAdded` carries `source`; its activity metadata is `{"source": "mcp"}` when set.
- Invariant: `completed_at` set iff `status=done`; a deleted todo can only be restored
  (purged after 7 days). Carry-over: open todos with past `due_date` are "overdue", never
  silently moved. A done todo is reopened before it can be dropped.
- Events: `TodoAdded`, `TodoCompleted`, `TodoReopened`, `TodoDropped`, `TodoRescheduled`
  (also activity: `todos.todo_*`), `TodoEdited`, `TodoMoved`, `TodoDeleted`, `TodoRestored`,
  `TodoPinned` (S4.4).

### Tasks (F3)
- **Task** (AR): `id, title, description_md, source: ExternalRef? (Jira), status
  (backlog|planning|in_progress|in_review|done|cancelled), repos: [RepoRef], plan: Plan?,
  checklist: [ChecklistItem], outcomes: [Outcome], agent_runs: [AgentRunId], time_spent`.
- **Plan** (VO): ordered `steps[]{title, description, status, agent_run_id?}` + `spec_md`.
- As built in S3.1: `Task{title, status, description_md, notes_md, jira: JiraSnapshot?
  (key, url, status, issue_type, priority, project, parent_key, labels, components — read
  once, never written, M3-D11), outcomes: [TaskOutcome{id, outcome: Outcome, source me|agent,
  run_id?}], active_run_ids, created_at, updated_at}`; events `Tasks.TaskCreated`,
  `TaskEdited`, `TaskStatusChanged`, `OutcomeAdded`, `OutcomeRemoved`. Plan and step runs
  arrived in S3.4–S3.5 (below).
- As built in S3.2: `Task.repos: [TaskRepo{path (absolute), name, base_branch}]` (≤ 5,
  distinct paths, JSONB column; not changeable while a run is active), event
  `Tasks.TaskReposChanged{paths, project}`. **ProjectRepo** (table `tasks.project_repos`,
  key project + path): `uses, last_used_at` — the repos picked per Jira project (M3-D9).
  **LocalRepo** (VO, from the scan, not stored): `path, name, base_branch, remote`.
- As built in S3.4: `Task.plan: Plan?`, `planner_run_id?`, `planning_error?`. **Plan** (VO,
  JSONB): `version` (+1 per planner run or edit), `summary, spec_md, acceptance_criteria[],
  risks[], steps: [PlanStep{n, title, description_md, acceptance_criteria[], repo_path,
  files[]}]` (1–10, `repo_path` one of the task's repos), `source` (run id or `me`),
  `created_at, approved_at?`. Rules: planning needs ≥ 1 repo and no planner already working;
  backlog → planning when it starts; the run's output becomes the plan or the old plan stays
  (`planning_error`); editing and approving are refused while a planner works; an edit with
  new content makes a new, unapproved version; approving doesn't move the task (M3-D19).
  Events `Tasks.PlanningStarted`, `PlanProposed` (activity "Plan ready for CET-88 (2
  steps)"), `PlanningFailed` (activity), `PlanEdited`, `PlanApproved` (activity).
- As built in S3.4b: `Task.context: [ContextDoc]` (≤ 20, a link once, JSONB).
  **ContextDoc** (VO): `id, kind (confluence|github|jira|web|file), title, url?, file?
  {name, size, media_type, type: text|pdf|image}, added_at, last_read? {at, chars}`. Events
  `Tasks.ContextAdded{doc_id, kind, title}`, `Tasks.ContextRemoved{doc_id}` (no activity).
  `AgentRun.context_docs: [RunDocument{file_name, title, kind, source, size, unit}]`.
- As built in S3.5: `Task.steps: [StepRun]`, `step_queue: [n]`, `queue_context_ids?`
  (JSONB columns). **StepRun** (VO, one per plan step that has started): `n, branch
  (wa/<KEY>-<n>-<slug>; without a key wa/task-<6 chars of the id>-<n>-<slug>; slug ≤ 30),
  start_point? (the earlier step's branch), status (running|waiting|done|failed|cancelled;
  not_started/queued are shown for steps without one), run_ids (oldest first; the last is
  current), started_at, finished_at?, cost_usd (all its runs), summary?, reason?`.
  `Plan.checked: [index]` (acceptance criteria ticked by hand; a new plan version starts
  unticked). Rules: a step starts only with an approved plan, no planner working, the task
  open and the step idle; it starts from the **latest earlier step in the same repo**, which
  must be done (`STEP_NOT_READY`), else from the base branch (M3-D2); the first step to start
  moves backlog/planning → in_progress (M3-D19); once a step started the plan can't be
  edited or re-planned (`PLAN_LOCKED`); *Start all* queues the steps not done, in order, and
  stops when one fails or is cancelled (M3-D24). Events `Tasks.StepStarted` (activity "Step
  1 started: CET-88 — <title>"), `StepFinished` (activity "Step 1 done: CET-88" /
  "failed: <why>"), `StepsStopped` (activity), `StepsQueued`, `StepWaiting`,
  `CriterionTicked`. `AgentRun.continues_id?`, `resume_session?`,
  `Workspace.start_point?`.
- As built in S3.6: `StepRun.pr: PullRequestProposal?` (status proposed|dismissed|opening|
  open|failed, title, body, base, head, diff_stat, commits [{sha, subject}], number?, url?,
  error?, opened_at?); `TaskOutcome.step?`. Rules: a done step with commits gets a proposal
  (M3-D29); opening needs that one approval, the step idle and — for a stacked PR — the
  previous step's PR open (`BASE_NOT_PUSHED`); the first PR adds a `pull_request` outcome
  and moves backlog/planning/in_progress → in_review; a done step's summary is one
  `summary` outcome per step (M3-D31). Events `Tasks.PullRequestProposed`,
  `PullRequestChanged`, `PullRequestOpened` (activity "Draft PR #123 opened: CET-88 step
  1"), `OutcomeChanged`.
- As built in S3.7: `PullRequestProposal.sync: PrSync?` (state open|merged|closed, ci
  passing|failing|running|none, review approved|changes_requested|review_required, base,
  synced_at, merged_at?) and `rewritten` (a rebased branch: its push needs force-with-lease
  after its card); `Task.prs_synced_at?`, `prs_sync_error?`, `done_hint_dismissed`,
  `cleaned_up_at?`. Derived: `needs_retarget(n)`, `can_rebase(n)`, `done_suggested`,
  `cleanup_targets()` (step runs, merged step branches). Events `Tasks.PullRequestMerged`
  and `CiFailing` (activity), `PullRequestsSynced`, `TaskCleanedUp` (activity).
- As built in S6.4: `Task.origin: WorkItemRef?` (where a task came from, e.g. the
  investigation behind a fix task; set once, `link_origin` adds a note and sets it if empty).
  Tasks offers the `FIX_TASKS` facade (F3).
- Invariant: cannot move to `done` while an agent run is `running`.

### Incidents (F2)
- **Investigation** (AR, S6.1, table `incidents.investigations`): `id, number (#1, #2… unique),
  kind(incident|bug), title (1–200), severity(SEV1..SEV4), status(open|investigating|mitigated|
  resolved|closed), sources: [SourceRef], notes_md, root_cause_md?, root_cause_unknown,
  opened_at, updated_at, resolved_at?, closed_at?`; timeline and hypotheses from S6.3.
  Events `Incidents.InvestigationOpened` (activity), `InvestigationChanged`,
  `InvestigationResolved` (activity). Where each source's read stands is saved without a new
  version, so an edit open in the app isn't refused by collection (S6.2).
- **SourceRef** (VO): `system(jira|newrelic|incidentio|slack), key, url, label, detail`
  (New Relic: entity · error · issue · alert); parsed from a pasted link or key. From S6.2:
  `state(pending|collecting|collected|failed|not_connected), reason?, collected_at?,
  took_ms?`; `ref` = `system:key`.
- **Signal** (AR, S6.2, table `incidents.signals`, its own aggregate so the investigation row
  stays small): `id, investigation_id, source? (system:key; none for mine), kind (ticket |
  comments | pull_requests | entity | error_rate | errors | deployments | issue | incident |
  slack_thread | updates | timeline | ai_investigation (S6.2b) | note | stack_trace | log_query | metric | link), title, body_md (≤ 20,000),
  data (chart points, deployments, error groups), url?, at?, added_by(app|me|agent), created_at`.
  S6.3: the investigator's new evidence is `added_by` agent (`source` `agent:run-N`, one of my
  kinds), kept but not editable.
  Only mine are edited or removed; the app's are replaced by collecting again. ≤ 200 per
  investigation. Events `Incidents.SignalAdded`, `SignalChanged` (refresh only, not
  activity).
- **Hypothesis** (AR, S6.3, table `incidents.hypotheses`): `id, investigation_id, statement (≤
  1,000), confidence 0–1 (2 decimals), evidence: [Evidence(text, signal_id?, url?)] (≤ 10),
  next_check, status(open|confirmed|rejected), added_by(agent|me), run?, updated_by_run?,
  edited, created_at, updated_at`. The investigator's need evidence. A run may update only an
  open agent hypothesis I haven't edited (`same_as`); mine, confirmed, rejected and edited ones
  are never changed by a run. Ranked: rejected last, then confidence, then newest. ≤ 50 per
  investigation. Events `Incidents.HypothesisAdded`, `HypothesisChanged` (refresh only).
- **Root cause** (S6.3): the Investigation keeps `root_cause_hypothesis_id`, so "exactly one"
  is one field; marking moves it, sets `root_cause_md` to the statement (editable) and
  confirms the hypothesis; rejecting the marked one unmarks it. Event
  `Incidents.RootCauseMarked` (activity: "Marked the root cause of #N · …").
- **InvestigationRun** (AR, S6.3, table `incidents.runs`): one agent run for the investigation,
  numbered per `profile` (`investigator` | `reproducer`, S6.5): `agent_run_id, repo, commit,
  repo_note, status(running|finished|failed|stopped), summary, reason, cost_usd, counts,
  started_at, finished_at`. S6.5 adds `hypothesis_id?` (None: the root cause), `branch`
  (`wa/inv-<n>-repro`, then `-2`…) and `repro: ReproResult{test_path, test_name, test_command,
  failure, why, verdict(fails_as_expected|not_reproduced|fails_otherwise|could_not_run),
  output (last 60 lines)}` — the verdict is the app's, from running the test again. Event
  `Incidents.FailingTestWritten` (activity) when it fails as expected.
- **Fix task** (S6.4): the Investigation keeps `fix_task_id, fix_task_title, fix_task_done`.
  Linking needs a root cause that isn't "unknown"; `fix_task_done` follows the task's status
  (read through `FIX_TASKS` when Tasks logs `tasks.status_changed`) and only drives a hint —
  it never changes the status. Derived `allowed_moves` (what the status menu offers).
- **TimelineEntry** (AR, S6.3, table `incidents.timeline_entries`): `id, investigation_id, at
  (with its zone), what (≤ 500), kind(source|agent|me|status), url?, signal_id?, source?
  (system:key), run?, created_at`. Source entries are replaced when that source is collected
  again; agent entries are kept; only mine are edited or removed; status entries come from
  `Incidents.InvestigationStatusChanged(previous, status)`. ≤ 500 per investigation.
- **InvestigationRun** (AR, S6.3, table `incidents.runs`): `id, investigation_id, number,
  agent_run_id (unique), repo?, commit?, repo_note?, status(running|finished|failed|stopped),
  summary, reason?, cost_usd?, counts{added, updated, timeline, signals}, started_at,
  finished_at?`. One running at a time. Events `InvestigationRunStarted`,
  `InvestigationRunFinished`.
- Invariant: `resolved` requires a `root_cause_md` or explicit "unknown" flag.

### Reviews (F4)
- **ReviewRequest** (AR): `id, pr: PrRef(owner, repo, number), facts: PrFacts(url, title,
  author, author_is_bot, draft, labels, additions, deletions, changed_files, head_sha,
  head_branch, ci(passing|failing|running|none), stacked, to_me, teams), requested_at,
  active, status(pending|in_progress|commented|approved|changes_requested|dismissed),
  snooze: Snooze(until | head_sha)?, order_key?, synced_at` (S5.1); `ai_review: AiReview?,
  my_comments_draft: [DraftComment]` (S5.3–S5.4). One row per PR (unique owner/repo/number);
  a request that is gone stays, inactive. Events: `Reviews.ReviewRequested` (new or again),
  `Reviews.RequestLeft`, `Reviews.ReviewRequestChanged` (facts, snooze or order). Score and
  order: F4 "The queue".
- Invariants: snooze and move only while active; a snooze until a time is in the future; a
  snooze "until new commits" ends when `head_sha` changes; leaving clears snooze and order.
- **AiReview** (AR, S5.3): `id, request_id, run_id, head_sha, state(running|done|failed|
  cancelled), checkout, checkout_note?, diff {file: commentable lines}, model, summary?,
  risk(low|medium|high)?, risk_reason?, findings[]{id, file, line, side(new|old),
  severity(blocker|major|minor|nit), category(bug|security|performance|test_gap|style),
  message, suggested_comment, on_diff}, cost_usd?, started_at, finished_at?, error?`. One per
  pr-reviewer run, the latest shown. Invariants: one running per request; *stale* when the
  PR's head isn't `head_sha`; a finding off the diff is a file note (`on_diff` false);
  malformed output fails it with the reason. Events: `Reviews.AiReviewStarted`,
  `Reviews.AiReviewFinished`. S5.4: `outcomes {finding_id: accepted(draft_id) | dismissed}`;
  accept / dismiss only when done and the finding is open, reopen clears it. Event
  `Reviews.AiFindingHandled`.
- **DraftComment** (AR, S5.4, table `reviews.draft_comments`): `id, request_id, file,
  line?, side(new|old), body (1–10,000 characters), finding_id?, head_sha, created_at,
  updated_at`. `line` null = a comment on the file. `head_sha` is the commit it was written
  on (S5.5 flags lines that moved). Kept when the request leaves; the request is
  `in_progress` while it has drafts. Event `Reviews.DraftCommentSaved`. S5.5: `line_text?`
  (the line's text when written; a comment on a changed line must be checked before posting);
  posted drafts are deleted.
- ReviewRequest (S5.5): `submitted(event)` → status commented | approved | changes_requested,
  `submitted_at`, inactive at once (snooze and order cleared); a later sync brings it back only
  for a request newer than `submitted_at` (then `pending`). Events `Reviews.ReviewSubmitted
  {pr, title, url, event, comments}` (activity `reviews.review_submitted`) and
  `Reviews.RequestLeft`.
- Invariant: draft comments are never posted without explicit user action.

### Study (F5)
- **StudySubject** (AR): `id, title, goal, depth(overview|deep), status(researching|ready|archived),
  sources: [Source], summary_md?, notes: [Note], questions: [string]`.
- **Source** (Entity): `kind(article|blog_post|paper|book|video|docs|repo), title, url,
  author?, published_at?, summary_md, key_points[], relevance(0-1), read_status`.
- **Note** (Entity): user-authored markdown, embedding for semantic search.

### Performance (F6)
- **Goal** (AR): `id, period: Period, title, kind (todos_closed | checkbox | counter), target,
  progress, parent_id? (roll-up: day → week/month, week → month), status (active|archived)`.
  Links to items (PRF-FR-01) arrive with the Tasks/Study modules. Invariants: progress ≥ 0;
  only the activity log moves automatic goals; a parent covers a longer period containing
  this one. Events: `GoalCreated`, `GoalEdited`, `GoalProgressed` (progress, target, achieved),
  `GoalAchieved` (activity `performance.goal_achieved`, once per crossing), `GoalArchived`,
  `GoalRestored` (Undo of archive, S2.9; automatic goals are recounted on restore).
- **WorkDay** (VO, S4.1): a date and its boundaries, from `WA_DAY_STARTS_AT` (04:00) to the
  next day's, in the user's timezone (M4-D6); a boundary inside a DST gap moves to the first
  valid minute. Goals keep calendar days; the daily review uses work days.
- **DailyReview** (AR): `id, date (unique), status (open | closed | skipped), opened_at,
  planned[]{todo_id, title, priority}, planned_at, went_well, blockers, energy (1-5)?,
  top3[]{title, todo_id?} (≤ 3), choices{todo_id: move_tomorrow | reschedule(due) | drop},
  closed_at?, closing (summary snapshot)?, reopened_at?` — the planned snapshot is the Today
  list when the day is opened (M4-D7). Opened by job `performance.open_day` at the boundary,
  at backend startup, or by the first request for today. Invariants: edits and choices only
  while open; reopen only until a later day is closed. Events: `DayOpened`, `DayEdited`,
  `DayClosed` (activity `performance.day_closed`), `DayReopened`, `DaySkipped`.
  Day coach (S4.3): `facts[]`, `suggestions[]{id, title, why, fact_ids, action (todo | goal),
  state open | added | dismissed, made}`, `coach{status, source ai | rules, run_id, runs,
  cost_usd, started_at, note}`; events `CoachStarted`, `SuggestionsProposed`,
  `SuggestionAccepted` (activity `performance.suggestion_added`), `SuggestionDismissed`.
  Start of day (S4.4): `started_at?` (set once by start or skip; the panel is due while it is
  null and the day is open); `start(planned)` retakes the snapshot; event `DayStarted`
  (activity `performance.day_started`, metadata `skipped`).
- **Reminder** (Aggregate, S4.5; one per user, table `performance.reminder`): `enabled, at
  (local time), weekdays (0 = Monday), answered_at?, last_shown_on?`; `set(...)`,
  `shown(day)` (once per work day), `next_at(now, today_closed)` (F6 "The reminder to close
  the day"). Events `ReminderChanged` (activity `performance.reminder_changed`),
  `ReminderShown`.
- **FocusSession** (Entity, P1): start/end, linked item.

### Impact (F8)
- **Delivery** (Aggregate): a merged PR of mine with size and flow, measured once when
  imported (S3.5.1), or a Jira ticket I delivered with its type, points, epic and role; a PR
  links to tickets by key (S3.5.2); a **Rating** (S3.5.3: the AI's level and reason, my level,
  the latest run) on each PR and ticket; a **Curation** (S3.5.4: pinned, hidden, a note) on the
  ticket of a ticket delivery or on a standalone PR. S3.5.5: the name on the slides
  (`impact.settings`) and each period's "What's next" (`impact.whats_next`), plain rows without
  events.
- **ReviewDone** (Aggregate): a PR by someone else I reviewed; frozen once it closes.
- **ImportRun** (Aggregate, one row): the GitHub import's cursor and last result.
- Reads GitHub and Jira only through the integrations `GITHUB` and `JIRA` facades, tasks
  through `TASKS_DONE` and agent costs through `AGENT_RUN_COSTS`; events
  `Impact.DeliveryImported`, `Impact.ReviewRecorded`, `Impact.ImportFinished` (activity),
  `Impact.ImportChecked`, `Impact.ImportFailed`, and for ratings `Impact.RatingStarted`,
  `Impact.DeliveryRated`, `Impact.RatingFailed`, `Impact.RatingPostponed`,
  `Impact.RatingOverridden`. Ratings run through the agents platform (`AGENT_RUNS`,
  `AGENT_RUN`, `AGENT_CANCEL`, the `complexity-rater` profile) and follow `Agents.RunFinished` /
  `Agents.RunStatusChanged` for runs it owns.

### Platform: Agents
- **AgentRun** (AR): `id, profile_id, owner: WorkItemRef, status(queued|running|waiting_approval
  |succeeded|failed|cancelled|interrupted), workspace (worktree path?), instructions,
  transcript (stream of events), tool_calls, approvals_requested, outcomes, cost{tokens, usd},
  started_at, finished_at`. As built (S3.4): `output` (structured output, JSONB) and
  `workspace.extra_repos` for read-only runs; `Agents.RunFinished` carries `owner`.
- **AgentProfile** (entity/config): see 04 (S3.4: `output_schema`, `read_only`).

### Platform: Activity
- **ActivityEntry**: `id, source_event_id (unique), source_event_type, occurred_at,
  recorded_at, kind, item: WorkItemRef, summary, metadata` — an append-only log fed by every
  `ActivityEvent` from all modules, recorded once per source event. Source of truth for F6.
- **Manual entries** (S2.8, M2-D18): kind `activity.manual`, logged by hand through the MCP
  tool `activity_log` — item `activity/entry/<id>`, `occurred_at` = when it happened (not in
  the future), metadata `link` (http(s)) and `source`. No goal counts them yet.
- Read via `GET /api/v1/activity?from&to&kind` (newest first, cursor pagination) and the
  `ActivityQueries` facade (`entries`, `count_by_kind` for a period).

## 4. Domain events (integration events)

Naming: `<Context>.<PastTense>` with payload containing ids + minimal data.

| Event | Emitted when | Main consumers |
|-------|--------------|---------------|
| `Todos.TodoCompleted` | todo done | Activity, Dashboard |
| `Tasks.TaskStatusChanged` | status changes | Activity, Dashboard |
| `Tasks.OutcomeAdded` | PR/doc linked | Activity, Performance |
| `Agents.AgentRunStarted/Progressed/Finished/ApprovalRequested` | agent lifecycle | owning module, Dashboard, notifications |
| `Incidents.InvestigationOpened/Resolved` | | Activity, Dashboard |
| `Reviews.ReviewRequested/ReviewSubmitted` | | Activity, Dashboard |
| `Study.SubjectReady` | research finished | Activity, notifications |
| `Performance.DayClosed` | day closed (activity `performance.day_closed`) | Dashboard, activity |
| `Performance.DayStarted` | start-of-day panel confirmed or skipped (activity `performance.day_started`) | activity |
| `Performance.ReminderChanged` | reminder to close the day set or turned off (activity) | activity; the main process looks again |
| `Performance.ReminderShown` | the reminder showed for a work day | — |
| `Performance.GoalProgressed` | | Dashboard |
| `Impact.ImportFinished` | the GitHub import brought new PRs or reviews (activity `impact.import_finished`) | activity; Impact's rating job |
| `Impact.DeliveryRated` | the complexity rater rated a PR or ticket (S3.5.3) | the page (live) |
| `Impact.RatingOverridden` | I set my own level, or cleared it | the page (live) |
| `Impact.DeliveryCurated` | I pinned, hid or noted a delivery (S3.5.4) | the page (live) |
| `Activity.ActivityRecorded` | an activity entry is logged (`happened_at` = source event time) | Performance, Dashboard |

All events are persisted via the outbox and forwarded to the UI over SSE.

## 5. Ubiquitous language

| Term | Meaning |
|------|---------|
| **Task** | A unit of engineering work to implement (usually a Jira ticket). |
| **Investigation** | Analysis of an incident or bug. |
| **Agent run** | One execution of an AI agent with a profile, owned by a work item. |
| **Outcome** | A concrete deliverable produced by work: PR, doc, summary, comment. |
| **Approval** | User consent required before an agent performs a side-effecting action. |
| **Daily review** | End-of-day reflection: what happened, what to change tomorrow. |
| **Subject** | A study topic researched by agents. |
