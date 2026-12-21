# F2 — Incidents & Bugs

Status: Draft · Module: `incidents` · Context prefix: `INC`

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
