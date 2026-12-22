# Plan — M6 Incidents

Status: **Done** (2026-12-22, PRs #80–#87; approved 2026-12-21 with proposals P1–P10) · Milestone: M6 (specs/12-roadmap.md)

Goal: one place to investigate a production incident or a bug. The app pulls in what the
ticket, New Relic, incident.io and Slack already know. An agent builds a timeline and ranks
hypotheses with evidence. I confirm the root cause, and the fix becomes a Task.
Exit criterion from the roadmap: *investigation with signals, hypotheses, fix task*.

Specs: F2 Incidents & Bugs (INC-FR-01 to 05, 07, 11 P0, plus INC-FR-06 P1), F1 (Incidents widget,
Waiting for you), F3 (a Task created from an investigation), 03 (Investigation, Signal,
Hypothesis), 04 (`incident-investigator`, `bug-reproducer` profiles), 07 (SEC-NFR-07, INC-NFR-02).
Design preview: F2 "Design preview (M6)".

## Your answers (2026-12-21)
| # | Topic | Decision |
|---|-------|----------|
| M6-D1 | Sources | An investigation opens from a **Jira bug key**, a **New Relic link**, an **incident.io incident** or a **Slack thread link**, or blank. |
| M6-D2 | Collection | **The app collects first, then the agent digs.** When an investigation opens, the app reads the fixed signals itself through read-only MCP calls, within seconds. The investigator runs only when I click *Investigate*. |
| M6-D3 | Investigator | Read-only **MCP tools** (New Relic, GitHub, Atlassian, incident.io, Slack) plus a **read-only checkout** of the affected repo; **Opus, $3 a run**. The run counts toward the daily agent budget. |
| M6-D4 | Scope | **F2 P0 plus the `bug-reproducer`** (INC-FR-06). The RCA write-up, incident.io sync with on-call status, PII redaction and similar-investigation search stay out of M6. |

## Proposals (not in your answers — tell me if you want them different)
- **P1 — Opening** (INC-FR-01). *New investigation* (`⌘N` on the page) takes one link or key, or nothing.
  - **What it understands:**
    - Jira `CET-123` or a browse URL
    - New Relic `one.newrelic.com` links (entity, errors inbox, alert or issue)
    - incident.io `app.incident.io/<org>/incidents/<id>`
    - Slack `…slack.com/archives/<C…>/p<ts>`
  - **Kind:** `bug` for Jira and blank, `incident` for New Relic alerts and incident.io; editable.
  - **Title and severity:** taken from the source when it has them (incident.io severity, Jira priority), otherwise SEV3; both editable.
  - More links can be added later as extra sources.
- **P2 — Collection** (INC-FR-02, 11).
  - **What the app reads from each source**, with read-only tools only (a tool marked read-only by its server, or on a fixed allowlist):
    - **Jira:** the description, comments and linked PRs.
    - **New Relic:** the error with its stack trace, the error-rate trend for the last 24 h (NRQL), and recent deployments of the entity.
    - **incident.io:** the summary, severity, status and its timeline.
    - **Slack:** the thread's messages.
  - **When something can't be read:** each source shows "collected", "failed: why" or "not connected — connect X in Settings → Integrations". The link is kept as a signal either way. *Collect again* re-reads.
  - **Manual signals:** I can add a signal myself: text, stack trace, log query and link, metric link, Slack thread, or PR / deploy.
  - **Storage:** signals are stored locally only (SEC-NFR-07).
  - The exact MCP tool names are confirmed against the servers you have connected during S6.2.
- **P3 — The investigator** (INC-FR-03).
  - **When it runs:** only when I click *Investigate*. It works with read-only MCP tools only, and any write tool is denied (INC-NFR-02).
  - **Its context:** the signals so far, plus a read-only checkout of the affected repo under `~/dev/projects`. The repo is taken from the signals (the New Relic entity's repo, the PRs) or picked by me. The checkout is at the deployed commit when a deployment names one, otherwise the default branch.
  - **Limits:** Opus, $3, 60 turns, 20 minutes.
  - **What it returns:**
    - a summary
    - timeline entries `{at, what, source link}`
    - hypotheses `{statement, confidence 0–1, evidence (signal ids or links), next check}`
    - new signals it found, such as a deploy or a query and its result
  - **Live log:** shown in the right panel.
  - **Run again:** keeps what I confirmed or rejected; new hypotheses are marked with their run.
- **P4 — Hypotheses** (INC-FR-04): confirm, reject, edit, or add my own. **Exactly one** can be the root cause. The root-cause text starts from the hypothesis's statement and I can edit it.
- **P5 — Timeline** (INC-FR-05), in time order:
  - events from the sources (incident.io timeline, deploys, the first error)
  - agent entries
  - my notes (*Add note*)
  - status changes

  Each entry is marked by who added it.
- **P6 — Status**:
  - **Flow:** open → investigating (on the first run) → mitigated → resolved → closed.
  - **Resolving** asks for the root cause or an explicit "unknown" (the F2 rule).
  - **Activity:** opening and resolving are written to the activity log.
- **P7 — Create fix task** (INC-FR-07): needs a root cause.
  - **What it creates:** a Task (F3) through a new Tasks facade. It carries:
    - title "Fix: …"
    - the root cause and the key evidence in its description
    - the affected repo
    - the Jira key when the investigation came from Jira
    - the repro branch when there is one
  - **Links:** the task and the investigation link to each other.
  - Nothing runs by itself: the task opens in Tasks, ready to plan.
- **P8 — The bug-reproducer** (INC-FR-06): runs only when I click *Write a failing test*, on a hypothesis or the root cause.
  - **Where it works:** a worktree on a new branch `wa/inv-<n>-repro` from the checkout's commit. It writes a test and runs it, inside that worktree only, the same way the implementer does.
  - **What I get back:** the branch, the commit, the test command and its failing output.
  - **Pushing:** nothing is pushed; that needs my approval, as for every agent.
  - **Limits:** Opus, $5, 60 turns, 30 minutes.
  - "Create fix task" passes the branch to the task.
- **P9 — Dashboard**: an **Incidents** widget (open investigations by severity and status) and *Investigation ready* (the investigator finished) in **Waiting for you**. The page is Incidents (`⌘4`), with a list (filters: kind, severity, status) and a detail page with tabs Overview · Signals · Hypotheses · Timeline · Agents.
- **P10 — Guardrail**: incidents never write to New Relic, incident.io, Slack or Jira. A Jira comment stays an approved action (SEC-NFR-14), and M6 posts none. This is recorded in INC-NFR-02 and 07.

## Slices (one PR each)
| Slice | What | Requirements | Done when |
|-------|------|--------------|-----------|
| S6.0 ✅ | **Design**: update the Investigation board and add *New investigation*, the Signals tab with per-source collection states, the investigator run, the reproducer result and the dashboard widget; images in F2. Reviewed with you before code | F2 | You approve the design |
| S6.1 ✅ | **Module + opening**: `incidents` module (generator), `Investigation` aggregate (kind, title, severity, status, sources), link parsing, create / edit / list; the Incidents page (`⌘4`) list and the detail Overview; `Incidents.InvestigationOpened` and activity | INC-FR-01 | I open an investigation from a link or blank and see it in the list |
| S6.2 ✅ | **Signals**: a read-only MCP reader in integrations; collection per source (Jira, New Relic, incident.io, Slack) with states and *Collect again*; manual signals; the Signals tab | INC-FR-02, 11 | A New Relic link brings in the stack trace, the error trend and recent deploys within 10 s |
| S6.2b ✅ | **incident.io and Slack signals**: incident.io with an API key (Keychain); the incident, its updates and timeline; Slack threads; both fill the New investigation dialog (`docs/plans/M6-S6.2b-incident-io-slack.md`) | INC-FR-02, 11 | An incident.io or Slack link brings in its signals |
| S6.3 ✅ | **Investigator + hypotheses + timeline**: `incident-investigator` profile (Opus, $3, structured output), read-only checkout of the affected repo, live log; Hypotheses tab (confirm / reject / edit / add, one root cause); Timeline tab with notes | INC-FR-03, 04, 05 | *Investigate* gives ranked hypotheses with evidence, and I mark the root cause |
| S6.4 ✅ | **Status, fix task, dashboard**: status flow and the resolve rule; *Create fix task* through a new Tasks facade, linked both ways; the Incidents widget and Waiting for you | INC-FR-07, F2 rule, F1 | A root cause becomes a Task linked to the investigation |
| S6.5 ✅ | **Bug reproducer**: `bug-reproducer` profile (Opus, $5), worktree branch, the test result as an outcome; passed to the fix task | INC-FR-06 | *Write a failing test* leaves a branch whose test fails for the right reason |
| — ✅ | Close the milestone (`finish-milestone`) | | READMEs, roadmap (`docs/close-m6`) |

Out of M6: the RCA / postmortem write-up (INC-FR-08), incident.io sync with on-call status
(INC-FR-09), similar investigations (INC-FR-10) and PII redaction (SEC-NFR-07's option).

## Design (S6.0, 2026-12-21)
Boards on the design canvas (row "M6 · Incidents"), previews in
[F2](../../specs/features/F2-incidents.md#design-preview-m6): Investigation (Hypotheses, updated),
Signals, Agents, Incidents list, New investigation, Resolve, Dashboard widget. Approved by you
on 2026-12-21. Details the plan didn't fix, shown in the design:
- *New investigation* shows the recognised source and what each source will be read for,
  with whether it's connected.
- The Signals tab has a *Sources* panel (collected · failed: why · not connected) and the
  *Investigate with* repo picker (at the deployed commit when a deploy names one).
- Each hypothesis says which run it came from and a *Next check*.
- The list's default filter is "Not closed"; a resolved investigation without a root cause
  shows "Unknown".
- The F2 *Write-up* tab is left out (INC-FR-08 isn't in M6).

## Specs to update along the way
F2 (decisions, API, as-built screenshots per slice), 03 (Investigation, Signal, Hypothesis,
TimelineEntry, events), 04 (the two profiles and their tools; the read-only MCP reader), 07
(INC-NFR-02 as a guardrail), 08 (Incidents keys), F1 (widget, Waiting for you), F3 (a task
from an investigation), and the READMEs when the milestone closes.

## Decisions not in the spec
| Decision | Why |
|----------|-----|
| The app collects through a read-only MCP reader (read-only tools or an allowlist only) | INC-NFR-02 holds for the app as well as the agent |
| A link that can't be read still becomes a signal, with the reason | Nothing I pasted is lost; I can connect the source and collect again |
| "Create fix task" goes through a new Tasks facade, not an event | The investigation needs the new task's id right away to link both ways |
