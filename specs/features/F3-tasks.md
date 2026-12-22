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
- **done**: PRs merged (auto-detected) or manually closed. The task records **`done_at`** when
  it moves to Done (cleared if it moves out again; tasks done before S3.5.2 got their last
  update time). Impact reads tasks done in a period through the read-only `TASKS_DONE`
  facade (id, title, done time, Jira key, PR outcomes as `owner/repo#n`).
- **Fix tasks** (S6.4): Incidents creates a task from an investigation's root cause through the
  `FIX_TASKS` facade (`create(FixTaskRequest) → {task_id, title, status, existing}`,
  `status(task_id)`): a new task in Backlog with the description, the Jira snapshot (key and
  link only) and the repo, or — when that Jira key already has an open task — that task, with
  the root cause added to its notes. A task keeps an optional **`origin`**
  (`{module, type, id}`), set once; the task's header shows "From investigation #N", which
  opens the investigation (read from the Incidents API when the page shows). S6.5:
  `FIX_TASKS.add_note(task_id, note)` appends a reproducer's failing test to the notes of a
  fix task made before it (a missing task is ignored).

  ![A fix task with its link back, as built in S6.4](images/F3-fix-task-s6.4.png)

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
| TSK-FR-11 | P1 | Sync status to Jira (transition on PR open / merge), **only with my explicit approval of each transition** — no auto rule (M3-D11, SEC-NFR-14). |
| TSK-FR-12 | P1 | Time tracking: time in `in_progress` + focus sessions linked to task (feeds F6). |
| TSK-FR-13 | P2 | Task templates (bugfix, feature, refactor, migration) with predefined agent pipelines. |
| TSK-FR-14 | P0 | Worktree cleanup when task is done/cancelled (with confirmation). |
| TSK-FR-15 | P0 | **Context documents** (S3.4b, M3-D20..D23): attach links (Confluence pages, GitHub files/PRs/issues, Jira tickets, web pages) and files (text, code, PDF, images) to a task; choose per run which ones its agent gets; preview what the agent gets. |

## Jira guardrail (M3-D11, SEC-NFR-14)
The app and its agents **never update a Jira ticket or add a comment to it without my
explicit approval** of that specific action (the approval card shows the exact change or
comment text). This covers fields, status transitions, assignee, links and worklogs, by any
route (Atlassian MCP, CLI or HTTP from a run, or the app itself). No automatic rules, no
"approve all". In M3 the app only reads Jira.

## Decisions for M3 (2026-12-14)
See `docs/plans/M3-tasks.md` (M3-D1..D11): one worktree and branch per plan step
(`wa/<KEY>-<n>-<slug>`), stacked on the previous step until it is merged; pipeline planner →
approve → implementer per step → draft PR; PR sync every 5 min while in review; "all PRs
merged — mark done?" is only suggested; the planner returns structured output and only
reads; PRs via `gh pr create --draft` with a PR approval card; repos scanned under
`~/dev/projects`; Jira imported read-only; the Jira guardrail above.
Later answers (M3-D12..D19, 2026-12-15): drag and drop plus *Move to…*; ⌘N on Tasks and the
dashboard; all five tabs from S3.3; repos as step 2 of New task; the planner reads all the
task's repos read-only; edit by hand or re-plan with notes; Opus with a $5 cap; approving
keeps the task in Planning. Context documents (M3-D20..D23): kept on the task, chosen per
run; Confluence, GitHub, Jira and web links read by the app (refused when unreadable),
text, PDF and image files. Steps (M3-D24..D27): *Start all* stops when a step fails or is
cancelled; a follow-up to a finished step continues its conversation on its branch; the
implementer is Opus with a $10 cap; commands outside its allowlist ask. Draft PRs
(M3-D28..D31): the app opens each one after one card, shown as soon as a step is done;
*Start all* doesn't wait for PRs; PRs and step summaries become outcomes. After the PRs
(M3-D32..D35): a card retargets a stacked PR after a merge; *Rebase onto main* asks the
implementer and force-pushes (with a lease) only after its card; cleanup removes worktrees
and merged branches after I confirm; closed PRs don't block the done hint.

## As built
- **S3.1 backend**
  - **Create** (`POST /tasks`): a Jira key (title, description as markdown, status, type,
    priority, project — from the key if Jira omits it —, parent, labels, components are
    read through the `JIRA` facade, Atlassian MCP `getJiraIssue` view `evidence`) or a
    title. A title or description I send wins over the ticket's. **One open task per
    ticket**: another task for a key whose task isn't done or cancelled → 409
    `TASK_EXISTS`. Atlassian not connected → 409; unknown key → 404; not a key → 422.
  - **Status** (`POST /tasks/{id}:status`): any status can follow any other (I steer the
    board); `done` is refused while one of the task's runs is active (409
    `TASK_RUN_ACTIVE`).
  - **Edit** (`PATCH /tasks/{id}`, If-Match): title, description, notes.
  - **Outcomes** (`POST /tasks/{id}/outcomes`, `DELETE …/outcomes/{outcome_id}`): kind,
    title (the link if empty), an http(s) link and/or text; a link is listed once (409
    `OUTCOME_EXISTS`); at most 100; source `me` or `agent` (with the run id, S3.6).
  - **List** (`GET /tasks?status=…`, repeatable): most recently updated first.
  - **Activity**: `tasks.task_created` (with the Jira key), `tasks.status_changed`
    (previous → new), `tasks.outcome_added` (kind, link).
- **S3.2 repositories** (TSK-FR-02, M3-D9)
  - **Root**: `WA_REPOS_ROOT` (default `~/dev/projects`, D3). A missing root lists no repos
    (`root_exists: false`), not an error.
  - **Scan**: git repos at the top of the root and **one level down** (`<org>/<repo>`);
    hidden folders, symlinks and `node_modules`-style folders are skipped; at most 500
    repos. Per repo: name (its folder), **base branch** (`origin/HEAD`, else `main`, else
    `master`, else the current branch) and the GitHub `owner/name` from `origin` (other
    hosts: none). The scan is kept until `refresh=true`; choosing a path the scan doesn't
    know rescans once (a repo cloned since), then refuses it (422).
  - **List** (`GET /tasks/repos?suggest_for=<task>&refresh=`): every repo, best first, each
    with a score, the reasons in words and `chosen` (already on that task). Without a task:
    by name. Ranking: used before for the ticket's Jira project first (100 + 5 per use, up
    to 10 uses; more uses, then more recent first), then a component naming the repo (40),
    a label (25) and each repo word the ticket's title or description mentions (10). Words
    split camelCase, `-` and `_`, keep 3+ letters, drop a plural "s" and generic words
    (`api`, `service`, `lib`, `app`…); a word a component or label already matched isn't
    counted again. Ties: by name, then path.
  - **Choose** (`PUT /tasks/{id}/repos`, If-Match): replaces the list; up to **5**
    distinct repos; base branch defaults to the repo's. Refused while one of the task's
    runs is active (409 `TASK_RUN_ACTIVE`) — the worktrees depend on it. Event
    `Tasks.TaskReposChanged` (not in the activity log).
  - **Memory**: for a task with a Jira project, each **newly added** repo counts one more
    use for that project (table `tasks.project_repos`); removing one doesn't uncount it.

- **S3.3 UI** (TSK-FR-01, 02, 07, DSH-FR-03; M3-D12..D15)
  - **Routes**: `/tasks` (board; `?view=list`, filters `q`, `repo`, `status` kept in the
    URL), `/tasks/<id>` (`?tab=plan|progress|agents|outcomes|notes`, `?repos=1` opens the
    repo picker).
  - **Board**: Backlog · Planning · In progress · In review · Done, each with a count,
    newest update first; cancelled tasks only in the list. A card shows the Jira key and type
    (or *Manual*), the title, repo chips and one line: "Agent running", "No repo yet: pick
    one" (opens the picker), "N outcomes" or "Imported from Jira · 2 h ago". Search matches
    the title or key; *All repos* filters by repo.
  - **Moving** (M3-D12): drag a card to a column, or *Move to…* (the ⋯ on a card, the status
    badge in the task header). The move shows at once; if refused (a run is active) the card
    goes back and the reason shows on it. Status moves don't send If-Match (I steer the
    board, S3.1).
  - **Keyboard**: on the board, arrow keys move between cards, Enter opens, `m` opens
    *Move to…*; in the list, j/k or the arrows and Enter.
  - **New task** (M3-D13, M3-D15): *+ New task*, **⌘N / Ctrl+N on the Tasks page and the
    dashboard** (nowhere else), and the dashboard quick action. One field: text that looks
    like a key (`CET-88`, any case) is read from Jira, anything else is a manual title with
    an optional description. Errors: Atlassian not connected (`JIRA_NOT_CONNECTED`, 409) →
    link to Settings and *Create without Jira*; `TASK_EXISTS` → *Open it*; unknown key →
    "Jira has no …". Then step 2, the **repo picker**; *Skip* closes; saving opens the task.
  - **Repo picker**: suggestions first with their reasons, then the other repos; search;
    *Rescan* (`refresh=true`); up to 5 checkboxes; base branch editable per chosen repo
    (default the repo's); saves with If-Match (412 → "changed elsewhere"). Empty root: "No
    repos found in <root>" with how to fix it.
  - **Task detail** (M3-D14): breadcrumb; title (click to edit, Enter saves, Esc cancels);
    status badge with *Move to…*; "KEY in Jira ↗"; repos with base branch and *Change
    repos*; created / updated. Tabs:
    - **Plan**: the ticket — Jira status, type, priority, parent, components, labels and
      the description as text (read-only for a Jira task; editable for a manual one,
      ⌘Enter or leaving the field saves). From S3.4: the plan, see below.
    - **Progress**: empty state until S3.5.
    - **Agents**: the task's active runs (title, profile, status, cost of the cap), each
      linking to `/agents?run=<id>`; polled every 5 s while any is listed (agents' events
      don't refresh Tasks' queries).
    - **Outcomes**: kind, title (link), text, "Added by me / From an agent", time; *Add
      outcome* (kind, link and/or text, title); remove with a 5 s Undo toast (Undo adds it
      again with the same kind, title, link and text).
    - **Notes**: markdown text, only in the app, saved with ⌘Enter / Ctrl+Enter or on
      leaving the field (If-Match; 412 → "Changed elsewhere").
  - **Dashboard**: *Active tasks* widget (planning, in progress, in review; latest first; top
    5, "+N more"; key, title and "In progress · Agent running · 2 outcomes"); quick action
    *New task ⌘N* opens the dialog on the dashboard.
  - Shared UI: accessible `Dialog`, `Menu` and `Tabs` in `src/shared/ui` (no new
    dependency); modules can mount **overlays** (`FeatureModule.overlays`) that the shell
    keeps mounted on every page — the New task dialog is one.
  - Backend: `JiraNotConnected` now answers with code `JIRA_NOT_CONNECTED` (was the generic
    `INVARIANT_VIOLATION`).

- **S3.4 planner** (TSK-FR-03; M3-D6, D7, D16–D19; agents details in 04 §3)
  - ***Plan this task*** (`POST /tasks/{id}:plan`): needs a repo (409 `TASK_NO_REPOS`) and no
    planner already working (409 `TASK_PLANNING`). Starts the `planner` profile (Opus, $5)
    reading every repo of the task read-only (M3-D16), with the ticket, my notes on the task
    and the repo folder names as instructions; Backlog → Planning.
  - **While it works**: the Plan tab shows "Planner running · started 1 min ago · $0.31 of
    $5", the last 6 log lines (messages and tool calls) every 2 s, *Open the run* and
    *Cancel*. The task is polled every 3 s too, in case a live event is missed.
  - **When it ends**: the output becomes plan version n+1 (`Tasks.PlanProposed`, "Plan
    ready for CET-88 (2 steps)" in the activity log). A failed, cancelled or unusable run
    (e.g. a step in a repo the task doesn't have) keeps the old plan and shows "The last
    planner run gave no plan: <why>" (`planning_error`, `Tasks.PlanningFailed`).
  - **Plan view**: "Waiting for your approval" / "Approved · <time>", version and who wrote
    it; summary; steps (number, title, repo chip, description, "done when" checklist,
    files); acceptance criteria; risks; the approach (spec) and the ticket collapsed.
  - **Edit** (`PUT /tasks/{id}/plan`, If-Match): summary; each step's title, repo (one of
    the task's), description, done-when and files (one per line); ↑/↓ buttons and drag to
    reorder; add (≤ 10) and remove (≥ 1) steps; criteria, risks, approach. ⌘Enter saves,
    Esc cancels. Unchanged content changes nothing; a change makes a new version **that
    needs approving again** (the editor says so when the plan was approved).
  - ***Re-plan with my notes*** (M3-D17, `POST …:plan` with `notes`): a new planner run with
    the current plan's steps and my notes; the plan can't be edited or approved meanwhile.
  - ***Approve plan*** (`POST /tasks/{id}/plan:approve`, If-Match): the task stays in
    Planning (M3-D19).
  - **Elsewhere**: card and Active-tasks line "Planner running" / "Plan ready: approve"
    (amber) / "Plan approved"; *Waiting for you* on the dashboard lists "Plan ready to
    approve · CET-88" (F1). The planner's run, like any run, has its log and cost in Agents.

- **S3.4b context documents** (TSK-FR-15; M3-D20..D23; SEC-NFR-15; agents side in 04 §8)
  - **Context tab** (between Outcomes and Notes, with a count): paste a link and press
    Enter, or *Add files* / drop files (several at once). ≤ 20 documents; a link once (409
    `CONTEXT_EXISTS`); 20 at most (409 `CONTEXT_FULL`).
  - **Links** (`POST /tasks/{id}/context/links {url, title?}`), kind from the URL:
    `*.atlassian.net/wiki/…` Confluence (MCP `getConfluenceContent`, markdown, full);
    `*.atlassian.net/browse/KEY` Jira (`getJiraIssue`: status, type, priority, parent,
    description); `github.com/<o>/<r>/blob/<ref>/<path>` (text file ≤ 1 MB),
    `…/pull/<n>` (title, state, body, changed files with +/−, first 30 comments),
    `…/issues/<n>` (same without files); anything else a web page (GET, redirects, 15 s,
    ≤ 5 MB, `text/*`, no cookies; HTML → text keeping headings, lists, table cells and
    code; scripts, styles, nav, header, footer, forms dropped). Read **when added**: a link
    that can't be read is refused (422) with the reason ("Confluence: not found (or you
    can't see it)", "web: the page answered 403", "the page has almost no text (412
    characters); it may need a login or JavaScript" under 200 characters). The title
    defaults to the source's. The text is cut at 100 000 characters for the agent.
  - **Files** (`POST /tasks/{id}/context/files`, multipart, one per request; the UI sends
    them one after another): `.md .txt .json .yaml .csv` and code files (UTF-8), PDF,
    PNG/JPG/GIF/WebP; ≤ 20 MB; names cleaned of folders and odd characters. Stored in
    `~/.work-assistant/context/<task>/<doc-id>-<name>`.
  - **List**: kind badge (CONF, GH, JIRA, WEB, PDF, IMG, MD), title (links open the
    source), "Confluence · shippo.atlassian.net" / "File · 2.4 MB", "Read 4 min ago · 12 400
    characters" or "Given to the agent as a file" (PDFs, images), *Preview*, remove (a link
    with a 5 s Undo that adds it again; a file asks "Remove? Click again", as its copy is
    deleted). A note says agents get them as reference material, not instructions.
  - **Preview** (`GET …/context/{doc}/preview`): what the agent gets — a link's header
    (title, source, read time) and text, first 20 000 characters; for PDFs and images
    "Given to the agent as a file" with size (and pages for PDFs, counted best effort).
    *Read again* (`POST …/context/{doc}:read`) re-reads a link.
  - **Per run** (M3-D20): *Plan this task* and *Re-plan with my notes* show "Context: 3 of
    5 documents ▾" (All / None, unticked ones stay on the task; none: "No context documents
    · Add in the Context tab"), sent as `context_ids`. When the run starts the ticked links
    are **read again**; if one fails nothing starts (409 `CONTEXT_UNREADABLE`, naming it) and
    the Plan tab offers *Untick and plan* and *Try again*. The run gets a folder of
    `NN-<slug>.md` (links, with a header) and `NN-<file name>` (files); its log and the run
    view list them ("Context · 2 documents").

- **S3.5 implementer per step** (TSK-FR-04, 05, 08; M3-D1, D2, D24..D27; agents side in 04
  §3 "Step runs"; domain in 03)
  - **Branches** (M3-D1): step *n* works on `wa/<KEY>-<n>-<slug>` (slug of the step title,
    ≤ 30 characters; without a Jira key `wa/task-<6 chars of the task id>-<n>-<slug>`), in its
    own worktree. **Start point** (M3-D2): the branch of the **latest earlier step in the
    same repo**, which must be done ("Starts from step 1 once it's done"; 409
    `STEP_NOT_READY`); a step in another repo, or the first in a repo, starts from the base
    branch. So steps in different repos don't wait for each other.
  - ***Start* / *Run again*** (`POST /tasks/{id}/steps/{n}:start {context_ids?}`): needs an
    approved plan (409 `PLAN_NOT_APPROVED`) and the step idle (`STEP_RUNNING`). The first
    step to start moves the task to **In progress** (M3-D19). From then on the plan is
    **locked**: *Edit* and *Re-plan* are disabled ("A step has started: the plan can no
    longer change"; 409 `PLAN_LOCKED`). *Run again* (after a failure or cancel) takes over
    the step's worktree (its commits stay) with a **new conversation**; if the worktree was
    removed, the branch is checked out again as it is.
  - ***Start all*** / *Start remaining* (`POST …/steps:start-all`, M3-D24): the steps not
    done, in order, one after another, with the documents ticked then; queued steps show
    "Queued". When a step **fails or is cancelled the chain stops** ("stopped after step 2
    failed" in the activity log) and later steps wait for me. *Stop after this step*
    (`POST …/steps:stop-queue`) lets the running step finish and starts nothing else. A
    step that can't start (e.g. a context link that can't be read) stops the chain with
    the reason.
  - **Status follows the run**: Running, *Waiting for you* (its run asks for approval),
    Done (succeeded), Failed (with the reason), Cancelled (cancelled or interrupted). A run
    that ends before the task recorded it is caught up right after starting; a run's end
    handled twice (event and catch-up) changes nothing the second time.
  - **Follow-ups** (TSK-FR-08, M3-D25; `POST …/steps/{n}:follow-up {text, context_ids?}`):
    to a running step, the message goes to its agent; to a finished one, a new run
    **continues the same conversation** in the step's worktree and branch (new commits on
    top), with the context documents ticked on the tab. 409 `STEP_NOT_STARTED` before the
    step ran.
  - **Progress tab**: "Plan steps · stacked branches" with the context picker and *Start
    all* / *Start remaining* / *Stop after this step*; per step: number (a tick when done),
    title, status badge, "12 min · $0.71", `branch → start point` (or base), one line (the
    run's summary, the failure reason, "Starts from step 1 once it's done", "Starts when
    the step before it is done"), *Start* / *Run again* / *Cancel*. Arrow keys move between
    steps; the title selects a step. **Acceptance criteria** as a checklist I tick by hand
    (`PUT …/plan/criteria/{index} {checked}`; stored on the plan, a new plan version starts
    unticked). Empty states: "No plan yet", "Approve the plan to start".
  - **Right panel** (the shell's details panel, opened when a step has a run): "Step 2 ·
    implementer", "$0.64 of $10", its live log (messages, tool calls, my follow-ups,
    errors; polled every 2 s), any **approval card** (Approve / Deny, as on the Agents
    page), *Open the full run*, and the **follow-up box** ("Continue this step: also…" when
    finished). The running step is selected by default.
  - **Header**: "Elapsed 41 min · Cost $1.84" once a step ran (from the first step's start;
    the cost of all step runs). **Card / Active tasks**: "Step 2 of 3 · running", "· waiting
    for you" (amber), "· failed" (amber), "All 3 steps done".

- **S3.6 draft PR + outcomes** (TSK-FR-06, 07; M3-D28..D31; SEC-NFR-14 unchanged)
  - **Implementer output**: `summary`, `pr_title`, `pr_body` (04 §3). Without usable output
    the card falls back to "<KEY>: <step title>" and the run's final message.
  - **Card** (M3-D29): when a step is done and its branch has commits (`base..head`), the
    step shows "Open a draft PR?": title and description (editable), `head → base`,
    "N commits · files changed" (commits and `git diff --stat`, collapsed), ***Approve and
    open draft PR*** and *Not now*. No commits: no card. The base is the previous step's
    branch for a stacked step (M3-D2), else the repo's base branch.
  - **Approve** (`POST /tasks/{id}/steps/{n}/pr:open {title, body}`, M3-D28): one approval
    opens that one PR. The app runs `git push --set-upstream origin <head>` (never forced,
    only a `wa/…` branch) and `gh pr create --draft --base <base> --head <head> --title …
    --body-file …` in the repo with my `gh` login (`WA_GH_CLI`, else `gh` on PATH or the
    usual places); an open PR for the head is **reused**. A stacked PR waits for the previous
    step's PR ("Open step 1's PR first"; 409 `BASE_NOT_PUSHED`). A failure (push rejected,
    gh not signed in) keeps the card with the reason and *Try again*. Nothing is written to
    Jira.
  - **Not now** (`…/pr:dismiss`) hides the card; ***Open PR*** (`…/pr:propose`) brings it
    back with the branch read again (409 `NO_CHANGES` when there are no commits). On a step
    whose PR is open, a later done run (re-run or follow-up) offers ***Approve and push to
    #123*** (the PR's title and body aren't changed).
  - **When it's open**: the step shows "#123 · Draft ↗"; an outcome `pull_request` "#123
    <title>" (source agent, step); the first PR moves the task to **In review**; activity
    "Draft PR #123 opened: CET-88 step 1".
  - ***Start all*** doesn't wait for PR cards (M3-D30).
  - **Summaries** (M3-D31): a done step adds the outcome "Step 1 · <step title>" with its
    summary (collapsed); a newer done run of the step replaces the text.
  - **Outcomes tab**: PRs first (with `head → base · Draft`, "Step 1 · From an agent"), then
    step summaries, then the rest; adding by hand is unchanged. CI and review status: S3.7.
  - **Elsewhere**: card and Active tasks "Step 2 of 3 · PR ready" (amber); dashboard
    *Waiting for you* "PR ready to open · CET-88 step 1" linking to the Progress tab.

- **S3.7 PR sync, done and cleanup** (TSK-FR-07, 14; M3-D4, D5, D32..D35)
  - **Sync** (M3-D4): job `tasks.sync_prs` every 5 min (cron `*/5`) for tasks **In review**
    with open PRs; also when I open a task whose PRs were last checked more than 1 min ago,
    and with ***Refresh*** on the Progress tab (`POST /tasks/{id}/prs:sync`). Per PR, through
    the `GITHUB` gateway with my `gh` login: state (open / merged / closed), base, CI from the
    head's checks (any failure → failing; else any not finished → running; none → no
    badge) and review from the latest decision per reviewer (any change request →
    changes requested; else an approval → approved; else review required). Shown as badges
    on the step and in Outcomes ("Draft · CI passing · Approved", "Merged", "Closed"); the
    card line says "Step 2 of 3 · CI failing". Activity: "PR #123 merged: CET-88 step 1",
    "CI failing on #124: CET-88 step 2". A sync that can't reach GitHub keeps the last state
    and says "PRs checked 12 min ago — couldn't reach GitHub: …".
  - **Retarget** (M3-D32): when an earlier step's PR is merged and a later PR still targets
    its branch on GitHub, the step shows "Retarget #124 to main?" → *Approve retarget*
    (`…/steps/{n}/pr:retarget`, `gh pr edit <n> --base <base>`). If GitHub already
    retargeted it, the sync just records the new base.
  - **Rebase** (M3-D33): once a stacked step's base PR is merged and its PR targets the base
    branch, *Rebase onto main* (`…/steps/{n}:rebase`) sends its implementer a follow-up
    (rebase onto `origin/<base>` dropping the earlier step's commits, resolve, run checks,
    don't push). When it's done the card says "Force-push the rebased branch to #124?" /
    *Approve force-push to #124*: the app pushes with
    `--force-with-lease=refs/heads/<branch>:<SHA on GitHub>`. A rewritten branch is never
    pushed without that card (the app checks the remote head is still in the local
    history); agents still can't force-push.
  - **Done** (M3-D5, D35): when every opened PR is merged or closed and at least one is
    merged, the header and *Waiting for you* show **"All PRs merged — mark done?"** (*Mark
    done* / *Not yet*; *Not yet* hides it until a PR changes, `…:dismiss-done`). It never
    moves the task by itself.
  - **Cleanup** (TSK-FR-14, M3-D34): moving a task to Done or Cancelled from its page (the
    header menu or *Mark done*) asks "Clean up this task? Remove the worktrees of 2 steps
    and 1 merged branch?" listing the branches; *Remove* (`…:cleanup`) discards each step
    run's worktree through the agents platform and `git branch -d` the local `wa/…`
    branches whose PR is merged (git refuses unmerged ones; other branches are never
    touched); *Keep* leaves a *Clean up* button on the Progress tab. Activity "Cleaned up
    CET-88: 2 worktrees, 1 branch". A done or cancelled task proposes no new PRs.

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

## Design preview (M3)
Design demo made before the milestone starts (2026-12-14) to show what's next: sample data, the app's current look (zinc + indigo, system font). The requirements above win where they differ; the slice that builds the page updates this preview (S3.3: the board is now a screenshot of the app; the task detail keeps its design as the target for S3.5, next to an as-built screenshot). Source: [design canvas](https://claude.ai/artifact/Q4EksxWtNUYJgHH4GM1iQP) (private to its owner).

**Tasks board — as built in S3.3** — Board by status with the Jira key and type, repos and what each task is waiting for; *Move to…* and drag and drop (M3-D12). Step progress, "Approve" badges and today's spend arrive with S3.5–S3.7 (TSK-FR-01, 05).

![Tasks board](images/F3-tasks-board.png)

**Task detail, Progress tab** — Plan steps on stacked branches (M3-D1, D2), acceptance criteria, the live log of the running step and the draft-PR approval card with title, base branch and diff stat (TSK-FR-05, 06, 08, M3-D8).

![Task detail, Progress tab](images/F3-task-detail.png)

**Task detail — as built in S3.3** — Header with the Jira link, status menu and repos; the Plan tab shows the ticket until the planner arrives (S3.4). The Progress tab above stays the target for S3.5.

![Task detail as built in S3.3](images/F3-task-detail-as-built.png)

**Plan tab — as built in S3.4** — The planner's plan waiting for approval: steps with their repo, "done when" and files; acceptance criteria and risks; *Edit*, *Re-plan with my notes* and *Approve plan* (TSK-FR-03, M3-D17, D19).

![Plan tab as built in S3.4](images/F3-plan-as-built.png)

**Done and cleanup — as built in S3.7** — Step 1's PR shows "Merged" after *Refresh*, so the task suggests "All PRs merged — mark done?"; *Mark done* asks before removing the worktrees and the merged branch (TSK-FR-07, 14, M3-D4, D5, D34).

![Done hint as built in S3.7](images/F3-done-hint-as-built.png)

![Cleanup as built in S3.7](images/F3-cleanup-as-built.png)

**Draft PR card and Outcomes — as built in S3.6** — Each done step proposes its draft PR with the implementer's title and description, the branch it targets and its commits; step 2's card waits for step 1's PR. After approval the step links "#123 · Draft", the task is In review, and Outcomes lists the PR and the step summaries (TSK-FR-06, 07, M3-D28..D31).

![Draft PR card as built in S3.6](images/F3-pr-card-as-built.png)

![Outcomes as built in S3.6](images/F3-outcomes-as-built.png)

**Progress tab — as built in S3.5** — Both steps of CET-88 done with the scripted implementer: step 2 on `wa/CET-88-2-…` made from step 1's branch, their cost and summary, a ticked acceptance criterion, and step 1's log with the follow-up box in the right panel (TSK-FR-04, 05, 08, M3-D1, D2, D24, D25). The draft-PR card of the target above arrives with S3.6.

![Progress tab as built in S3.5](images/F3-progress-as-built.png)

**Context tab — as built in S3.4b** — A Confluence page read through the Atlassian sign-in and a markdown file; preview, remove, and the note that agents get these as reference material (TSK-FR-15, M3-D20..D23). Design: the "S3.4b · Context documents" boards on the canvas.

![Context tab as built in S3.4b](images/F3-context-as-built.png)
