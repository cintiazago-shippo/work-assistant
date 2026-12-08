# F3 — Tasks (implement new work with agents)

Status: Draft · Module: `tasks` · Context prefix: `TSK`

## Purpose
Take a piece of work (usually a Jira ticket) from idea to merged PR with AI agents doing
most of the mechanical work, while I can always see **progress**, **running agents**,
and **outcomes** (PRs, docs, commits).

## Lifecycle
```
backlog → planning → in_progress → in_review → done
                 ↘ cancelled (from any)
```
- **planning**: `planner` agent reads ticket + code and writes a plan/spec (markdown with
  steps & acceptance criteria). I edit/approve it.
- **in_progress**: one or more `implementer` runs execute plan steps in worktrees;
  `doc-writer` can run in parallel.
- **in_review**: draft PR(s) opened (with approval); CI and review status synced.
- **done**: PRs merged (auto-detected) or manually closed.

## Functional requirements
| ID | P | Requirement |
|----|---|-------------|
| TSK-FR-01 | P0 | Create task from Jira key (fetch title, description, acceptance criteria via Atlassian MCP) or manually. |
| TSK-FR-02 | P0 | Associate one or more local repositories (path + base branch). Repos are discovered by scanning **`~/dev/projects`** (configurable root, decision D3) for git repos; the app suggests repos by matching ticket text/components to repo names and remembers repos used per Jira project. |
| TSK-FR-03 | P0 | Run `planner` agent → Plan with ordered steps, acceptance criteria, risks, files likely touched. Plan is editable markdown + structured steps. |
| TSK-FR-04 | P0 | Start `implementer` for the whole plan or a single step, in a dedicated git worktree + branch (`wa/<KEY>-<slug>`). |
| TSK-FR-05 | P0 | **Progress view**: plan steps with status, checklist, running agents (live log in right panel), elapsed time and cost. |
| TSK-FR-06 | P0 | Approvals inline (push, open PR, comment, ticket transition). PRs are always opened as draft, using the repo's PR template. |
| TSK-FR-07 | P0 | **Outcomes** panel: PRs (with CI status, review status, merged), docs, commits, summaries — added by agents or manually. |
| TSK-FR-08 | P0 | Send follow-up instructions to a running or finished agent ("also handle the null case"). |
| TSK-FR-09 | P1 | Spawn multiple agents in parallel on independent steps (separate worktrees); option for stacked PRs. |
| TSK-FR-10 | P1 | Review agent changes in-app (diff viewer) before allowing push; "open in editor" button. |
| TSK-FR-11 | P1 | Sync status to Jira (transition on PR open / merge) with approval or auto rule. |
| TSK-FR-12 | P1 | Time tracking: time in `in_progress` + focus sessions linked to task (feeds F6). |
| TSK-FR-13 | P2 | Task templates (bugfix, feature, refactor, migration) with predefined agent pipelines. |
| TSK-FR-14 | P0 | Worktree cleanup when task is done/cancelled (with confirmation). |

## Agent pipeline (default)
`planner` → (user approves plan) → `implementer` (per step or all) → run tests →
self-review with `pr-reviewer` profile → user reviews diff → approval → draft PR →
`doc-writer` (optional) → done.

## Acceptance criteria
- **Given** Jira key `CET-123` **when** I create a task **then** title/description are imported
  and the task appears in backlog and on the dashboard "Active tasks" once started.
- **Given** an approved plan with 3 steps **when** I start implementation **then** a worktree
  is created, step statuses update live, and I can read the agent log while it runs.
- **Given** the agent wants to open a PR **then** I get an approval card with title, body
  and diff summary; on approve, a **draft** PR is created and appears under Outcomes with CI status.
- **Given** a task has a running agent **when** I try to mark it done **then** I'm blocked with a clear message.
- **Given** the linked PR is merged **then** the task moves to `done` (or suggests it) and
  `Tasks.OutcomeAdded` / status events feed the activity log.

## UI
Kanban board (by status) + list view. Task detail: header (Jira link, status, repos) ·
**Plan** · **Progress** · **Agents** · **Outcomes** · **Notes**. Right panel = live agent log.
