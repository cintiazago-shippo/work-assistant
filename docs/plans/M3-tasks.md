# Plan — M3 Tasks

Status: **Done** (2026-12-16, PRs #41–#54) · Milestone: M3 (specs/12-roadmap.md)

Goal: take a Jira ticket to draft PRs with agents doing the mechanical work, while I see
progress, running agents and outcomes. Exit criterion from the roadmap:
*ticket → draft PR flow works end-to-end*.

Specs: F3 Tasks (TSK-FR-01..08, 14 are P0), 03 Domain (Task, Plan), 04 Agents (planner /
implementer profiles, approvals), F1 (Active tasks widget, DSH-FR-03 "New task"),
07 Security.

## Decisions for M3
| # | Topic | Decision |
|---|-------|----------|
| M3-D1 | Workspace per step (your answer, 2026-12-14) | **One worktree and branch per plan step**: `wa/<KEY>-<n>-<slug>` (n = step number). Each step run gets its own worktree (M2-D8). |
| M3-D2 | Stacked steps (your answer) | Step *n* branches from step *n−1*'s branch while that one isn't merged, and its draft PR targets it (**stacked PRs**); from the base branch once the earlier PR is merged (or for step 1). |
| M3-D3 | Pipeline in M3 (your answer) | **planner → (I approve the plan) → implementer per step → draft PR**. Self-review with `pr-reviewer` comes with Reviews (M5); `doc-writer` and parallel steps (TSK-FR-09) later. |
| M3-D4 | PR sync (your answer) | While a task is `in_review`, its PRs (CI checks, review state, merged) are checked **every 5 min** with my `gh` login, also when I open the task and with *Refresh*. Stops when the task is done or cancelled. |
| M3-D5 | On merge (your answer) | When all of a task's PRs are merged the task **suggests** "All PRs merged — mark done?"; it doesn't move by itself. Removing worktrees asks for confirmation (TSK-FR-14). |
| M3-D6 | How a plan comes back | The `planner` profile returns **structured output** (JSON schema: steps with title / description / acceptance criteria / files likely touched, risks, spec markdown) through the runner port; the agents platform stores it as the run's outcome and Tasks reads it after `Agents.RunFinished`. No parsing of free text. |
| M3-D7 | Planner workspace | The planner reads the repo in a **worktree of the base branch** with read-only tools (Read, Grep, Glob, read-only Bash like `git log`) plus Atlassian and GitHub read-only MCP; it can't edit. |
| M3-D8 | Opening PRs | (Who: superseded by M3-D28 — the app opens it after my approval.) The implementer opens the PR with `gh pr create --draft` in its worktree (GitHub MCP stays read-only, M2-D16), filling the repo's PR template. The approval card shows **title, body, base branch and `git diff --stat`**. PRs are always draft (M2-D7). |
| M3-D9 | Repos | Found by scanning `~/dev/projects` (setting `WA_REPOS_ROOT`, D3) for git repos (top level and one level down); base branch = the remote's default. Suggestions rank repos by matching the ticket's text, components and labels to repo names, and repos used before for the same Jira project come first. |
| M3-D10 | Jira import | Title, description (as markdown), status, type, priority, components, labels and link come from `JiraGateway` (S2.7, read-only). Acceptance criteria are taken from the description; no Jira writes in M3 (transitions are TSK-FR-11, P1). |
| M3-D11 | **Jira guardrail** (your rule, 2026-12-14) | A Jira ticket is **never updated** (fields, transitions, assignee, links, worklogs) and **no comment is added** without my **explicit approval of that one action**. Agents: Atlassian MCP write tools and shell commands that reach Jira (`acli`, `jira`, HTTP to `*.atlassian.net`) always **ask** — even when a profile's allowlist matches — and are **denied** while Atlassian is read-only (today). The app: `JiraGateway` only reads; no automatic rule writes to Jira; a future write needs an approval card with the exact change or comment. No "approve all" or remembered approvals for Jira. SEC-NFR-14, 04 §5, F3. |
| M3-D12 | Moving tasks (your answer, 2026-12-15) | On the board a card moves by **drag and drop** or with a ***Move to…*** menu (on the card and in the task header), so the keyboard can do it too. |
| M3-D13 | New task shortcut (your answer) | **⌘N / Ctrl+N** opens New task on the **Tasks page and the dashboard** only (08: ⌘N = new item in the current section). |
| M3-D14 | Tabs before their slices (your answer) | The task page has all five tabs from S3.3: Plan shows the ticket, Progress an empty state, Agents the task's runs, Outcomes and Notes work. |
| M3-D15 | When repos are picked (your answer) | **Step 2 of the New task dialog** (Skip allowed), and from the task header any time. |
| M3-D16 | Planner and several repos (your answer, 2026-12-15) | The planner reads **all** the task's repos, read-only: a detached worktree per repo at its base branch, removed after the run; each step names its repo. |
| M3-D17 | Changing a plan (your answer) | **Edit by hand** (a new version to approve again) and ***Re-plan with my notes***: a new planner run that gets the current plan and the notes. |
| M3-D18 | Planner model and cap (your answer) | **Opus, $5 per run** (the M2-D4 cap). |
| M3-D19 | *Approve plan* (your answer) | The task **stays in Planning**; it moves to In progress when its first step starts (S3.5). |
| M3-D20 | Context documents (your request and answers, 2026-12-15) | Links and files are kept **on the task** (Context tab, ≤ 20) and **chosen per run**: *Plan* / *Re-plan* (and each step in S3.5) shows them all ticked; unticked ones stay on the task. Slice **S3.4b**, between S3.4 and S3.5. |
| M3-D21 | Context links | **Confluence pages, GitHub (file, PR, issue), other Jira tickets, any web page**. Google Docs/Drive later (no Google connection). |
| M3-D22 | How links reach the agent | **The app reads them**: when added (refused with the reason if it can't), and again when a run starts; a ticked link that can't be read stops the run (409 `CONTEXT_UNREADABLE`, naming it). Agents get them as reference material, not instructions (SEC-NFR-15). |
| M3-D23 | Context files | **Text, markdown, code, PDF, images** (png, jpg, gif, webp), up to 20 MB each. |
| M3-D24 | *Start all* stops (your answer, 2026-12-15) | Steps run one after another; when one **fails or is cancelled the chain stops**, and later steps wait until I re-run it or start the next myself. |
| M3-D25 | Follow-ups to a finished step (your answer) | **Continue the same conversation** (the agent's session) in the same worktree and branch; new commits go on top. A running step gets the message directly. |
| M3-D26 | Implementer model and cap (your answer) | **Opus, $10 per run**. |
| M3-D28 | Who opens the PR (your answer, 2026-12-15) | **The app, after one approval card** — replaces M3-D8's "the implementer opens the PR". The implementer returns `pr_title` / `pr_body` (filling the repo's PR template); the card shows title and body (editable), base branch, `git diff --stat` and commits; *Approve* pushes the step's branch and runs `gh pr create --draft` with my `gh` login. One approval = one PR. |
| M3-D29 | When the card appears (your answer) | **As soon as the step is done.** *Not now* hides it; the step keeps *Open PR*. |
| M3-D30 | *Start all* and PRs (your answer) | **The chain doesn't wait**: the next step starts from the previous step's local branch while its PR card waits. |
| M3-D31 | Automatic outcomes (your answer) | **The draft PRs** (step, base, link) **and each step's summary** (one per step; a newer done run replaces its text). |
| M3-D32 | Retarget after a merge (your answer, 2026-12-16) | When step *n*'s PR is merged and GitHub didn't retarget step *n+1*'s PR, a card **"Retarget #124 to main?"**; *Approve* runs `gh pr edit --base` (one approval, one write). |
| M3-D33 | Squash merges (your answer) | ***Rebase onto main*** sends the step's implementer a follow-up (rebase, resolve, check, don't push); pushing the rewritten branch needs its own card ("Force-push the rebased branch to #124?") and the app pushes with `--force-with-lease`, step branches only. Agents still can't force-push. |
| M3-D34 | Cleanup (your answer) | After I confirm on Done / Cancelled: the task's **worktrees** and its local `wa/` branches **whose PR is merged** (`git branch -d`); unmerged branches stay. |
| M3-D35 | Closed PRs (your answer) | A PR closed without merging **doesn't block** "All PRs merged — mark done?" when at least one PR is merged; it shows "Closed". |
| M3-D27 | Implementer shell (your answer) | Commands outside the allowlist **ask** (approval card); `git push` and `gh pr` always ask; Jira routes as M3-D11. |

## Slices (one PR each, in order)

| # | Slice | Contents | Requirements | Done when |
|---|-------|----------|--------------|-----------|
| S3.1 | Tasks backend + Jira guardrail | **Guardrail first (M3-D11)**: the approval policy treats any Jira change or comment as *ask, one action per approval*, overriding profile allowlists (Atlassian MCP write tools, `acli` / `jira` / `curl`·`http` to `*.atlassian.net`), deny while read-only; tests for each route. Then `make new-module name=tasks`; `Task` aggregate (backlog → planning → in_progress → in_review → done, cancelled from any; can't be done while a run is active), `Plan` VO, outcomes, notes; create manually or **from a Jira key** (M3-D10, `JIRA` facade); `Tasks.TaskCreated / TaskStatusChanged / OutcomeAdded` → activity log; API: create, list (by status), get, edit, change status, add/remove outcome, notes | TSK-FR-01, 07 (manual), 03 Task, SEC-NFR-14 | A run trying `acli jira workitem comment …` gets an approval card even with `acli` allowlisted; `POST /tasks {jira_key: "CET-88"}` creates a task with the ticket's title and description; events reach the activity log |
| S3.2 | Repositories | Repo scanner (M3-D9) with a cache refreshed on demand; `GET /tasks/repos?suggest_for=<task>`; associate repos (path + base branch) with a task; remembered repos per Jira project | TSK-FR-02 | Creating a task for a CET ticket suggests the repos I used before for CET first |
| S3.3 | Tasks UI | Tasks page: **board** by status and **list**; *New task* dialog (Jira key or manual, shortcut, dashboard quick action); task detail: header (Jira link, status, repos) and tabs **Plan · Progress · Agents · Outcomes · Notes**; dashboard **Active tasks** widget | TSK-FR-01, 02, 07, DSH-FR-03 | From the dashboard I create a task from a Jira key, pick a repo, and see it on the board |
| S3.4 | Planner | Agents platform: profiles may declare an **output schema** (structured output through `AgentRunnerPort`, stored as the run's outcome, scripted runner supports it); `planner` profile (M3-D6, M3-D7); *Plan* starts it (task → planning); the plan appears as editable steps + spec markdown; **Approve plan** | TSK-FR-03, 04 §2–3 | A real planner run on a CET ticket produces a plan with steps I can edit and approve |
| S3.4b | Context documents (your request, 2026-12-15) | Context tab: links (Confluence, GitHub, Jira, web) read on add, files (text, PDF, images); preview of what the agent gets; per-run checklist on Plan / Re-plan; runs get a context folder, listed in their log and run view (M3-D20..D23) | TSK-FR-15 | I add a Confluence page, a GitHub PR and a PDF to CET-88, plan with two ticked, and the planner's run lists exactly those two |
| S3.5 | Implementer per step | `implementer` profile; workspaces with an explicit **branch and start point** (M3-D1, M3-D2); *Start step* / *Start all* (one after another); step status follows its run; **Progress** tab: steps, checklist, running agent with the live log in the right panel, elapsed time and cost; follow-ups to a step's run | TSK-FR-04, 05, 08 | Step 1 runs in `wa/CET-88-1-…`, step 2 starts from step 1's branch; I follow both logs live |
| S3.6 | Draft PR + outcomes | PR approval card (M3-D8); the PR a run opens becomes an outcome (`Tasks.OutcomeAdded`), stacked PRs target the previous step's branch; task → in_review on the first PR; **Outcomes** tab (PRs, commits, docs, manual links) | TSK-FR-06, 07 | **Exit criterion**: ticket → plan → step run → approved draft PR, listed under Outcomes |
| S3.7 | PR sync, done and cleanup | Job every 5 min for tasks in review (M3-D4) via `GitHubGateway`: CI, review state, merged; outcomes and the widget show them live; "All PRs merged — mark done?" (M3-D5); when a step's PR is merged the next step's PR is retargeted to the base branch (if GitHub didn't); worktree cleanup on done / cancel with confirmation | TSK-FR-07, 14, F3 acceptance | Merging the PRs on GitHub updates the task within 5 min and suggests done; done removes the worktrees after I confirm |

Exit criterion is met at S3.6; S3.7 completes the milestone. After S3.7 is merged, a
`docs/close-m3` PR updates the root and sub READMEs, the roadmap and this plan
(`finish-milestone` skill, 10 §5).

## Spec updates in these slices
- F3: decisions M3-D1..D10 (workspace per step, stacking, pipeline, sync, suggest done, PR
  approval card, repo suggestions, Jira import fields).
- 04: structured output for profiles (§2–3), `planner` / `implementer` profile details,
  workspace branch + start point.
- 03: Task / Plan as built (step branch, run, PR per step).
- F1: Active tasks widget contents.
- 07 SEC-NFR-14, 04 §5 and F3 "Jira guardrail" (M3-D11) — written with this plan.

## Risks and checks
- **Structured output through the Claude Agent SDK**: verified first in S3.4 against my
  login; fallback is the planner writing `plan.json` in a temp folder that the platform reads.
- **Stacked PRs after a merge**: GitHub retargets a PR when its base branch is deleted on
  merge; if the repo doesn't delete branches, S3.7 retargets it (with approval, it writes
  to GitHub).
- **Cost**: a plan plus several step runs per ticket; the per-run $5 cap and the daily $80
  cap (M2-D4) apply; the Progress tab shows the task's total.

## Not in M3
Parallel steps (TSK-FR-09), in-app diff viewer (TSK-FR-10), Jira transitions (TSK-FR-11; when they
come, each one needs my approval, M3-D11),
time tracking (TSK-FR-12), templates (TSK-FR-13), self-review and doc-writer (M5 / later).
