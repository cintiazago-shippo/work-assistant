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
Design demo made before the milestone starts (2026-12-14) to show what's next: sample data, the app's current look (zinc + indigo, system font). The requirements above win where they differ; the slice that builds the page updates this preview. Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner).

**Investigation detail, Hypotheses tab** — Hypotheses with confidence and evidence (confirm, reject, mark root cause), the mixed human and agent timeline, and Create fix task (INC-FR-03, 04, 05, 07).

![Investigation detail, Hypotheses tab](images/F2-investigation.png)
