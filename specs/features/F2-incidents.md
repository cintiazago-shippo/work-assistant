# F2 — Incidents & Bugs

Status: P0 and INC-FR-06 done (M6, 2026-12-22: opening, signals, investigator, hypotheses and timeline, status and fix task, bug reproducer); INC-FR-08–10 planned · Module: `incidents` · Context prefix: `INC`

## Purpose
Speed up analysis of production incidents and bugs: collect signals in one place, let
agents correlate them, track hypotheses and a timeline, and end with a root cause, a fix
(task/PR) and a write-up (postmortem).

## User flows
1. **Open investigation** from: Jira bug key, incident.io/PagerDuty incident, New Relic
   error/alert link, Slack thread link, or blank.
2. App **auto-collects signals** via MCP: ticket description, error/stack trace, recent
   deploys/PRs on the affected service, related logs/metrics queries, Slack thread.
3. Start **`incident-investigator`** agent → it builds a timeline and proposes ranked
   hypotheses with evidence links.
4. User confirms/rejects hypotheses, adds notes; can start **`bug-reproducer`** to write a
   failing test in a worktree.
5. **Fix**: one click "Create fix task" → creates an F3 Task pre-filled with root cause,
   repro test and affected repo.
6. **Close**: generate a postmortem / RCA draft (markdown → optional Confluence page) and a
   Jira comment, both requiring approval.

## Functional requirements
| ID | P | Requirement |
|----|---|-------------|
| INC-FR-01 | P0 | Create investigation (incident or bug) manually or from an external ref (Jira, New Relic, incident.io URL). |
| INC-FR-11 | P0 | Observability source for v1 is **New Relic** (decision D2): the investigator can run NRQL queries, read the errors inbox, APM traces and deployment markers for the affected entity. |
| INC-FR-02 | P0 | Signals board: add/view signals (text, stack trace, log query + link, metric link, Slack thread, PR/deploy). Auto-collect on creation when integrations are configured. |
| INC-FR-03 | P0 | Run `incident-investigator` agent; stream its progress; result = timeline entries + hypotheses with confidence and evidence. |
| INC-FR-04 | P0 | Hypotheses list: confirm / reject / edit; exactly one may be marked root cause. |
| INC-FR-05 | P0 | Timeline view (chronological, mixed human + agent entries). |
| INC-FR-06 | P1 | `bug-reproducer` agent creates a failing test in a worktree; outcome links the branch/commit. |
| INC-FR-07 | P0 | "Create fix task" creates a Task (F3) via the Tasks facade/event, linking both ways. |
| INC-FR-08 | P1 | Generate RCA/postmortem draft from a template (summary, impact, timeline, root cause, action items); export to markdown or Confluence (approval). |
| INC-FR-09 | P1 | Active incidents list synced from incident.io/PagerDuty with on-call status shown on Dashboard. |
| INC-FR-10 | P2 | Similar past investigations suggested via semantic search on root causes. |

## Non-functional
- INC-NFR-01: Sensitive data in signals stays local; optional PII redaction before LLM (SEC-NFR-07).
- INC-NFR-02: Investigator agent is read-only on external systems by default.

## Acceptance criteria
- **Given** a New Relic error/alert link **when** I create an investigation **then** the stack trace,
  error rate trend and recent deployments for that entity are added as signals within 10 s
  (via the New Relic MCP server).
- **Given** the investigator finished **then** I see ≥1 hypothesis with confidence and
  evidence links, and the run is listed as an outcome of type `report`.
- **Given** I mark a hypothesis as root cause and click "Create fix task" **then** a Task is
  created with the root cause in its description and both items link to each other.
- **Given** status `resolved` without root cause **then** the app asks me to fill it or mark "unknown".

## UI
List (filters: kind, severity, status) → Detail page with tabs: **Overview** (summary,
status, severity, links) · **Signals** · **Hypotheses** · **Timeline** · **Agents** · **Write-up**.

## Opening, the list and the overview (S6.1, docs/plans/M6-S6.1-incidents-module.md)
- **Sources** a link or key can be (parsed on this machine, no network):
  | Paste | Source |
  |-------|--------|
  | `CET-123`, `…atlassian.net/browse/CET-123`, a board link with `selectedIssue=` | Jira · the key |
  | `one.newrelic.com/…` with an entity guid (path or `entityGuid=`), an errors-inbox link, `…/issues/<id>`, `…/alerts/<id>` | New Relic · the guid or id (entity · error · issue · alert) |
  | `app.incident.io/<org>/incidents/<id>` | incident.io · the id |
  | `<team>.slack.com/archives/<C…>/p<ts>` | Slack · channel and thread ts |
  Anything else: "Not a Jira key or a New Relic, incident.io or Slack link". The same source
  twice on one investigation is kept once; at most 20 sources.
- **Opening** (*New investigation*, `⌘N` on the page): link or key (what it recognised shows
  under the field as I type), title (filled from the source from S6.2, see below), kind
  (incident for a New Relic issue or alert and incident.io; bug otherwise), severity (SEV3).
  Opens the new investigation. Each gets a running number (`#12`). Activity: "Opened
  investigation #12 · <title>".
- **List** (`⌘4`): severity, title with `#n · kind · sources`, status, root cause (first line,
  "Unknown", or —), updated (time today, else the date); newest updated first; filters Kind ·
  Severity · Status (default **Not closed**), kept while the app is open. Empty: "No
  investigations yet".
- **Detail** `/incidents/{id}`: header (severity, title, status menu, `#n · kind · opened`,
  links to the sources); tabs Overview · Signals · Hypotheses · Timeline · Agents. Overview:
  title (saved on leaving the field), kind, severity, notes (saved as I type), sources (add a
  link, remove). The other tabs are empty until their slices.
- **Status**: open, investigating and mitigated move freely; resolving needs the root cause or
  "unknown" (the Resolve dialog, S6.4; the API refuses `resolved` by PATCH with 409); closed
  only after resolved; a resolved or closed investigation reopens as investigating. The menu
  offers the moves the server allows (`allowed_moves`, below).
- **API**: `POST /incidents/sources:parse` `{link}` → `{source{system, key, url, label,
  detail}, kind}`; `POST /incidents` `{source?, title?, kind?, severity?}` (201; a title or a
  link; without a title, the source's label); `GET /incidents?kind=&severity=&status=`
  (`not_closed` default, `all`) → `{items}`; `GET /incidents/{id}`; `PATCH /incidents/{id}`
  `{title?, kind?, severity?, notes_md?, status?}` with `If-Match` (412 stale);
  `POST /incidents/{id}/sources` `{link}`; `DELETE /incidents/{id}/sources/{index}`.

![Incidents list, as built in S6.1](images/F2-list-s6.1.png)
![Investigation overview, as built in S6.1](images/F2-overview-s6.1.png)

## Signals (S6.2, docs/plans/M6-S6.2-signals.md)
- **When**: right after an investigation opens with a source and when a source is added, a
  background job (`incidents.collect`, one retry) reads every source in parallel; *Collect
  again* re-reads all of them, *Read again* one. Each read has 25 s. Re-reading a source
  replaces the signals the app made from it; mine are never touched; a failed read keeps the
  old ones. While a source is being read the tab refreshes every 1.5 s.
- **What is read** (only tools that read, INC-NFR-02):
  | Source | Tools | Signals |
  |--------|-------|---------|
  | Jira key | `getJiraIssue`, `listJiraIssueComments` (latest 20); GitHub search `is:pr "KEY" org:…` (`WA_GITHUB_ORGS`) | ticket (type · status · priority, description) · comments · PRs that mention the key (a failing search only drops this one) |
  | New Relic entity / error link | `get_entity`; `execute_nrql_query` (fixed NRQL: APM `percentage(count(*), WHERE error IS true) FROM Transaction`, other types `count(*) FROM TransactionError`, `SINCE 24 hours ago TIMESERIES 30 minutes`); `list_entity_error_groups` (top 5) + `search_errors` (latest stack trace); `list_change_events` | entity · error rate (chart) · errors with the stack trace · deployments (last 24 h) |
  | New Relic issue / alert link | `search_incident` | the issue (title, priority); then the entity signals for its first entity |
  | incident.io link (S6.2b) | `incident_show(id, include=[investigation])`; `incident_update_list` and `incident_timeline_list` (one page of 50 each) | incident (reference · name; status, severity, roles, the Slack channel, reported / resolved, "merged into …", summary) · incident.io's AI findings, titled "incident.io AI — not confirmed" · status updates (newest first: time · who · status / severity change, then the message) · timeline (oldest first). A failing updates or timeline read drops only that signal |
  | Slack thread link (S6.2b) | `slack_read_thread(channel_id, message_ts, limit=200)` | the thread: "Slack thread in #channel · N replies", each message as "name · time" then its text, parent first; Slack markup made readable (`@name`, `#channel`, "label (url)"); e-mail addresses dropped |
  Arguments are renamed to what the server's tool schema calls them (`guid` → `entityGuid`);
  a server without one of these tools is skipped for that signal. Answers are read
  defensively (JSON or text).
- **Severity from the source**: Jira Highest → SEV1, High → SEV2, Medium → SEV3, Low/Lowest →
  SEV4; New Relic issue CRITICAL → SEV2, HIGH → SEV3, others → SEV4; an entity link gives none.
  incident.io (named per organisation, S6.2b): a digit in the name maps to it (`SEV 0`/`P1` →
  SEV1, 4 and up → SEV4); otherwise Critical → SEV1, Major → SEV2, Minor → SEV3, Low → SEV4;
  any other name gives none (`incident_show` doesn't give the organisation's whole list, so
  "by order" isn't possible). Slack gives none; its title is the parent's first line (≤ 80
  characters).
- **New investigation** reads the source's title and severity as the link is recognised
  (up to 5 s, "Reading it…"); both fill the form until I change them; a source that can't be
  read shows why next to it. With a link the title may stay empty (the source's label, then
  its own title once collected — the only collection write that makes a new version).
- **Signals tab** (count on the tab): a field to add a source link, *Add signal…*, *Collect
  again*; cards newest first with the source (or "You") and time: the error-rate chart (line,
  deployments as dashed markers), errors (other groups, then the stack trace in monospace),
  and the rest as text, with *Open* for a link. Mine: note, stack trace, log query, metric,
  Slack thread, link — title plus details or a link; *Edit* (kind stays) and *Remove*; the
  app's can't be edited or removed (409), only re-read. **Sources panel**: each source with
  Waiting · Collecting… · Collected · Failed · Not connected, the reason or the read time,
  *Read again*, and *Open Settings → Integrations* when not connected; "Read with read-only
  tools only. Signals stay on this Mac."
- **Settings → Integrations → Incident sources**: a card each for New Relic, incident.io and
  Slack with the server URL, a note, and the tools Incidents reads with (✓ when the server
  lists it). *Connect* adds the read-only OAuth server (or adopts the one already pointing at
  that URL or host); signing in is the server's *Sign in* in the list. **incident.io uses an
  API key** (S6.2b; its OAuth would need an admin to allow `127.0.0.1` as a redirect domain):
  the card asks for the key (created in incident.io under Settings → API keys, view-only), sent
  as `Authorization: Bearer …` and kept in the Keychain; once connected, *Change key* replaces
  it; a refused key reads "incident.io refused the key — change it in Settings →
  Integrations". Slack asks for my
  Slack app's client ID and secret (the secret goes to the Keychain) and shows the redirect
  URL to add to that app (a loopback port picked once and kept); the app needs the user scopes
  for reading threads (`channels:history`, `groups:history`). The URLs are settings
  (`WA_NEWRELIC_MCP_URL`, `WA_INCIDENTIO_MCP_URL`, `WA_SLACK_MCP_URL`) for another region, a
  proxy or a test server.
- **Limits** (SEC-NFR-07): signals stay in this app's database; a signal's text is cut at
  20,000 characters (with a note), at most 200 signals per investigation, 200 KB per tool
  answer.
- **API**: `POST /incidents/sources:preview` `{link}` → `{source, kind, title, severity,
  reason}`; `GET /incidents/{id}/signals` → `{items, sources}` (sources with `state`, `reason`,
  `collected_at`); `POST /incidents/{id}/sources:collect` `{ref?}` (`system:key`; 202);
  `POST /incidents/{id}/signals` `{kind, title, body_md, url?}` (201); `PATCH`/`DELETE
  /incidents/{id}/signals/{signal_id}` (mine; 409 for the app's); `GET
  /integrations/incident-sources`; `POST /integrations/incident-sources/{system}:connect`
  `{client_id?, client_secret?, api_key?}` (the response's `auth`: `oauth` or `api_key`).

![Signals tab, as built in S6.2](images/F2-signals-s6.2.png)
![Incident sources in Settings, as built in S6.2b](images/F2-incident-sources-s6.2b.png)
![Signals from incident.io, as built in S6.2b](images/F2-signals-incident-io-s6.2b.png)
- **What people wrote is data** (S6.2b): Slack messages, incident updates and summaries are
  stored and shown as text only; the investigator (S6.3) gets them marked as data, never as
  instructions (07).

## Investigator, hypotheses and timeline (S6.3, docs/plans/M6-S6.3-investigator.md)
- **Investigate with** (Signals tab, under Sources): a clone under `WA_REPOS_ROOT` (from
  Tasks' `LOCAL_REPOS` facade). Suggested: a repo named in the PRs signal, else a clone whose
  name matches the New Relic entity. Or **no repo**: signals and read-only tools only, and the
  summary says the code wasn't read. The commit is the one a deployment names (fetched when
  needed; "the deployed commit … isn't in the clone" otherwise), else the default branch.
  *Investigate* (then *Run again*) is off while a run is going; "Opus, up to $3 · sends the
  signals to Claude · read-only tools only". The first run moves an open investigation to
  *investigating*.
- **The run** (`incident-investigator`, 04): given `investigation.md`, `signals.md` (each with
  its id) and, from the second run, `hypotheses.md`; returns a summary, ≤ 8 ranked
  hypotheses (statement, confidence, evidence with signal ids or links, next check,
  `same_as`), ≤ 30 timeline entries and ≤ 10 new signals. Applying it (your answer Q1): a
  hypothesis with `same_as` an open agent hypothesis I haven't edited updates it ("Run 2 ·
  updated"); anything else is added ("Run 2"); mine, confirmed, rejected and edited ones are
  never touched; unknown signal ids and non-http links are dropped. A failed, stopped or
  budget-paused run records why and changes nothing.
- **Hypotheses tab**: the root cause on top ("From the hypothesis you marked · edit as you
  like", saved on leaving the field); hypotheses ranked (rejected last, confidence, newest)
  with where they came from (Run N · updated · edited / Yours), the confidence bar, evidence,
  next check; *Edit*, *Reject* / *Undo reject*, *Confirm* / *Undo confirm*, *Mark root cause* /
  *Unmark root cause*; *Add my own* (statement, confidence, evidence one per line, next
  check). Exactly one root cause: marking another moves it, the marked one is confirmed, a
  rejected one can't be marked, rejecting the marked one unmarks it. The timeline is beside it.
- **Timeline** (tab and side panel), oldest first, 24-hour times, a dot per who added it:
  from a source (deploys, the incident reported, incident.io timeline items — replaced when
  the source is collected again), the investigator (with its run), me (*Add a note or paste a
  link*; edit and remove mine), status changes ("Status: Open → Investigating").
- **Agents tab**: the investigator's runs, newest first: status, summary, what it added,
  time, Opus, cost, duration and what it read ("read label-service at a1c9e07" or "signals
  and read-only tools only"). The right panel shows the selected (default: latest) run's log;
  denied tools show as "Denied … : read-only", skipped servers as warnings. The header adds
  "N investigator runs · $X".
- **Overview**: the root cause can be edited there too (`root_cause_md` on the investigation).
- **API**: `GET /incidents/{id}/repos`; `GET`/`POST /incidents/{id}/runs` (`{repo_path?}`,
  202); `GET`/`POST /incidents/{id}/hypotheses`; `PATCH /incidents/{id}/hypotheses/{hid}`
  (If-Match); `POST /incidents/{id}:root-cause` `{hypothesis_id | null}`; `GET`/`POST
  /incidents/{id}/timeline`, `PATCH`/`DELETE /incidents/{id}/timeline/{eid}` (my notes; 409
  for others); `PATCH /incidents/{id}` takes `root_cause_md`.

![Hypotheses tab, as built in S6.3](images/F2-hypotheses-s6.3.png)
![Agents tab, as built in S6.3](images/F2-agents-s6.3.png)
![Timeline tab, as built in S6.3](images/F2-timeline-s6.3.png)

## Status, fix task and dashboard (S6.4, docs/plans/M6-S6.4-status-fix-task.md)
- **Status menu** (header): the current status, then what the server allows from it
  (`allowed_moves`): from open, investigating or mitigated, the other two and *Resolve…*;
  from resolved, *Reopen (investigating)* and *Close*; from closed, *Reopen (investigating)*.
  Each change adds a status entry on the timeline (S6.3).
- **Resolve dialog** (design S6.0): *Write the root cause* (prefilled with the root cause, from
  the hypothesis I marked or what I wrote) or *Root cause unknown*; *Resolve* is off until one
  is given. It sends the version it was based on (412 when the investigation changed
  meanwhile). The list's root-cause column then shows the first line or "Unknown".
- **Create fix task** (INC-FR-07), on the root-cause card (Hypotheses tab) and in the header:
  needs a root cause that isn't "unknown" (409 `NO_ROOT_CAUSE` otherwise). It goes through
  Tasks' `FIX_TASKS` facade (F3) and makes a task in **Backlog** (your answer Q2; nothing runs
  by itself):
  | Field | From |
  |-------|------|
  | title | "Fix: <investigation title>" (≤ 200 characters) |
  | description | `## Root cause` (the text), `## Evidence` (the marked hypothesis's, a link when it has one), `## Next check`, then "From investigation #N" |
  | repos | the clone the latest investigator run read (matched by name under `WA_REPOS_ROOT`), when there was one |
  | Jira | the investigation's first Jira source, when there is one |
  | origin | the investigation (`WorkItemRef(incidents, investigation, id)`) |
  When that Jira key already has an open task, that task is **linked instead** (your answer
  Q1): the same text is added to its notes and its origin is set if it has none. Once made,
  the button becomes "Fix task: <title>", which opens the task; asking again returns the same
  task.
- **Linked both ways**: the investigation keeps `fix_task_id`, `fix_task_title` and
  `fix_task_done`; the task shows "From investigation #N", which opens the investigation.
- **The fix task is done** (P4): when Tasks records the task's status change (activity
  `tasks.status_changed`), the investigation asks Tasks for the status and keeps
  `fix_task_done` (and the title) current. While it's done and the investigation can still be
  resolved, the header shows "The fix task is done — resolve?" with *Resolve…*. It never
  resolves by itself: the status is mine to change.
- **List**: a *Fix task* column with the link (✓ in front when done), or —.
- **Dashboard** (F1): the **Incidents** widget (order 25): investigations that are open,
  investigating or mitigated, most severe first, then the most recently changed; at most 5,
  each with its title, severity, status and number; "N open" and *All investigations*;
  empty: "No open investigations." **Investigation ready** in Waiting for you (top 3, then
  "+N more ready"): the latest investigator run finished, no root cause marked or written,
  the investigation is open, investigating or mitigated, and it has open agent hypotheses —
  "<title> · N hypotheses to review", newest run first. It goes away when I mark or write the
  root cause, confirm or reject them all, or resolve.
- **API**: `POST /incidents/{id}:resolve` `{root_cause_md?, unknown}` with `If-Match`;
  `POST /incidents/{id}/fix-task` (the investigation, with the fix-task fields; again → the
  same task); `GET /incidents/waiting` → `{items[{id, number, title, severity, hypotheses,
  finished_at}]}`. `InvestigationResponse` gains `fix_task_id`, `fix_task_title`,
  `fix_task_done` and `allowed_moves`.

![Create fix task on the root cause, as built in S6.4](images/F2-fix-task-s6.4.png)
![Resolve, as built in S6.4](images/F2-resolve-s6.4.png)
![Dashboard with Incidents and Investigation ready, as built in S6.4](images/F2-dashboard-s6.4.png)

## Bug reproducer (S6.5, docs/plans/M6-S6.5-bug-reproducer.md)
- ***Write a failing test*** (INC-FR-06) on the root-cause card (not when the cause is
  "unknown") and on each open or confirmed hypothesis that isn't the root cause; off ("Writing
  a test…") while a reproducer run for the investigation is going. A dialog picks the clone
  (your answer Q1): by default the one the latest investigator run read, at its commit; another
  clone starts from its default branch; without a clone it says so. "Opus, up to $5 · writes a
  test on a new local branch · nothing is pushed". Starting moves to the Agents tab. Without a
  root cause and without a hypothesis: 409 `NO_ROOT_CAUSE`; a rejected hypothesis: 409.
- **The run** (`bug-reproducer`, 04): its own worktree on the new local branch
  `wa/inv-<n>-repro` (`-2`, `-3`… later), given `target.md` (the root cause, or the hypothesis
  with its evidence and next check), `investigation.md` and `signals.md`. It writes the smallest
  test that fails because of that cause, runs it, commits only the test, and returns the test,
  the command that runs only it, the failure line and why.
- **The verdict** (your answer Q2): when it ends, the app runs `test_command` again in the
  worktree itself — only when the command starts with an allowed test runner, without a shell,
  5 minutes at most — and keeps the last 60 lines: **Test fails as expected** (it fails, the
  agent says it reproduced the bug, and the output has its failure line) · **Not reproduced**
  (it passes, or the agent couldn't) · **Fails for another reason** (it fails without that line,
  e.g. an import error) · **Couldn't run the test** (not an allowed runner, or out of time). The
  commit is the worktree's head.
- **Agents tab**: investigator and reproducer runs in one list, newest first. The reproducer's
  card: "bug-reproducer · a failing test for the root cause" (or for "<hypothesis>"), the
  verdict, the summary, branch, commit, "Not pushed", "Added `<path>::<name>`", the command and
  its output in a terminal block, why, and time · Opus · cost · duration. The right panel shows
  its log ("In its own worktree: test runners and local git run without asking; anything else
  asks. Nothing is pushed."). The header says "N investigator runs, N failing tests · $X".
- **After it**: a timeline entry by the agent ("Failing test on wa/inv-12-repro (fails as
  expected)", with any verdict); activity "Wrote a failing test for #12 · <title>" only when it
  fails as expected. *Create fix task* adds `## Failing test` (branch and commit "(local, not
  pushed)", test, command, failure line) from the latest run that failed as expected; when the
  fix task already exists, that text is added to the task's notes (your answer Q3). The fix
  task's steps still start from the base branch (Q4: not in M6).
- **Nothing is pushed**: `git push` goes through the approval card like every agent's, and the
  app offers no push. My checkout is never touched; the worktree is cleaned up like other runs'.
- **API**: `POST /incidents/{id}/repro-runs` `{repo_path, commit?, hypothesis_id?}` (202);
  `GET /incidents/{id}/runs` items gain `profile`, `hypothesis_id`, `branch`, `repro`.

![The reproducer's result on Agents, as built in S6.5](images/F2-reproducer-s6.5.png)

## Design preview (M6)
Design S6.0 (2026-12-21, approved), made before the M6 slices; the requirements and the plan
(`docs/plans/M6-incidents.md`) win where they differ, and each slice that builds a page adds
its as-built screenshot. Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP)
(private to its owner), row "M6 · Incidents".

**Incidents list** — severity, title with its source, status, root cause (or "Unknown"),
updated; filters kind · severity · status (default "Not closed"); *New investigation* (⌘N).

![Incidents list, design S6.0](images/F2-list-s6.0.png)

**New investigation** — one link or key; the recognised source and what it says (title,
severity) fill the form; kind and severity editable; what the app reads from each source,
read-only, and whether it's connected.

![New investigation, design S6.0](images/F2-new-investigation-s6.0.png)

**Signals tab** — collected signals as cards (New Relic error rate with the deploy marked,
stack trace, deploys; incident.io summary); a link that couldn't be read stays as a link with
the reason; the *Sources* panel (collected · failed: why · not connected); add a link or a
signal, *Collect again*; *Investigate with* the repo at the deployed commit (Opus, up to $3).

![Signals tab, design S6.0](images/F2-signals-s6.0.png)

**Hypotheses tab** — the root cause (editable, from the hypothesis I marked) with *Write a
failing test*; hypotheses with their run ("Run 2 · new"), confidence, evidence and *Next
check*; Edit · Reject · Confirm · Mark root cause, *Add my own*; the status menu, *Run again*,
*Create fix task*; the timeline beside it with *Add a note*.

![Hypotheses tab, design S6.0](images/F2-hypotheses-s6.0.png)

**Agents tab** — the bug-reproducer's result (branch, commit, "Not pushed", the failing test
output), the investigator runs with cost and what they read, the live log; the fix task link
in the header.

![Agents tab, design S6.0](images/F2-agents-s6.0.png)

**Resolve** — write the root cause or choose "Root cause unknown".

![Resolve, design S6.0](images/F2-resolve-s6.0.png)

**Dashboard** — the Incidents widget (open investigations by severity and status) and
"Investigation ready" in Waiting for you.

![Dashboard, design S6.0](images/F2-dashboard-s6.0.png)
