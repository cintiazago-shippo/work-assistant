# 04 — Agents & MCP

Status: Draft

Agents are a **platform capability** used by Tasks, Incidents, Reviews, Study and
Performance. Modules never talk to an LLM SDK directly; they go through ports.

## 1. Ports (application layer)

As built (S2.1, `platform/agents/application/ports.py`): the platform owns runs, approvals,
budgets and the log; a runtime adapter only executes one run through a `RunSession`.

```python
class AgentRunner(Protocol):          # one per runtime: claude (S2.2), scripted (demo/tests)
    runtime: Runtime
    async def run(self, session: RunSession) -> RunResult: ...   # raises RunFailure

class RunSession(Protocol):           # given by the RunSupervisor to the runtime
    prompt: str; profile: AgentProfile; workspace: Workspace
    async def log(self, kind, payload) -> None                    # a line of the live log
    async def authorize(self, tool, tool_input) -> (allowed, note)  # policy; asks me if needed
    async def progress(self, *, cost_usd, turns, session_id) -> None  # enforces budgets
    def messages(self) -> AsyncIterator[str]                       # my follow-ups

class LlmPort(Protocol):              # for single-shot calls (summaries, suggestions)
    async def complete(self, prompt: Prompt, schema: type[T] | None = None) -> T | str: ...
    async def embed(self, texts: list[str]) -> list[Vector]: ...
```

Default adapter: **Claude Agent SDK (Python)** (`ClaudeSdkRunner`), authenticated with my
**Claude Code login** — the one-year token from `claude setup-token`, stored in the macOS
Keychain (M2-D1, replaces "company API key"); an API key also works. It runs the Claude Code
CLI installed on the Mac (`WA_CLAUDE_CLI`, PATH, usual install folders); the SDK's own
430 MB copy is not shipped in the app. User/project Claude settings are not loaded, so the
approval policy is the only source of permissions; the repo's `CLAUDE.md` is appended to
the prompt instead. The port allows adding other providers
(OpenAI Agents SDK, local models) without touching modules. See [ADR-0002](adr/0002-agent-runtime-claude-agent-sdk.md).

## 2. AgentRunSpec

```yaml
profile: implementer            # AgentProfile id
owner: {module: tasks, type: task, id: ...}
instructions: |                 # rendered from the profile prompt template + context
  ...
context:                         # attached context, rendered into the prompt
  - spec_md / jira issue / incident signals / PR diff / study goal
workspace:
  kind: git_worktree | temp_dir | none
  repo_path: ~/dev/shippo/foo
  base_branch: main
  branch: wa/CET-123-short-title
mcp_servers: [github, atlassian, filesystem]     # subset of configured servers
allowed_tools: [Read, Edit, Bash(pytest:*), mcp__github__*]
approval_policy: ask_for_side_effects            # see §5
limits: {max_turns: 80, max_cost_usd: 5, timeout_min: 60}
expected_outcomes: [pull_request, summary]
```

## 3. Built-in agent profiles

Profiles are data (YAML in `backend/agent_profiles/`, user-overridable in
`~/.work-assistant/agents/`). Each module contributes its own via `agent_profiles()`.

| Profile | Module | Purpose | Typical tools / MCP | Outcome |
|---------|--------|---------|--------------------|---------|
| `planner` | Tasks | Read ticket + repo, produce implementation plan/spec | atlassian, github, read-only fs | Plan (markdown) |
| `implementer` | Tasks | Implement a plan step in a worktree, run tests, commit | fs (worktree), bash (scoped), github | Commits, draft PR |
| `doc-writer` | Tasks | Write/update docs, ADR, Confluence page draft | fs, atlassian | Document |
| `incident-investigator` | Incidents | Dig into an investigation's signals and code; ranked hypotheses with evidence and a next check, timeline entries, new signals (S6.3: Opus, $3, 60 turns, 20 min; `read_only`, `git_worktree_readonly`, `repo_optional`; structured output) | `newrelic`, `incident-io`, `slack`, `atlassian`, `github` (read-only tools only; a server that isn't connected is skipped with a warning); `investigation.md`, `signals.md` (with ids), `hypotheses.md` on later runs as context files; the clone at the deployed commit when one is picked | Hypotheses + timeline + signals |
| `bug-reproducer` | Incidents | Write the smallest test that fails because of the root cause or a hypothesis, and commit only the test (S6.5: Opus, $5, 60 turns, 30 min; `git_worktree` on a new local branch `wa/inv-<n>-repro` from the picked clone and commit; structured output `{summary, reproduced, test_path, test_name, test_command, failure, why}`) | **no MCP servers**: `target.md`, `investigation.md`, `signals.md` as context files; test runners (`pytest`, `uv run`, `make test`, `npm test`, `npm run`, `npx vitest`, `go test`) and local git (`status`, `diff`, `log`, `show`, `add`, `commit`) run without asking, anything else asks, `git push` always asks; the app runs the test again for the verdict | Test commit + verdict |
| `pr-reviewer` | Reviews | Pre-review a PR: summary, risk, findings by line (S5.3: Opus, $2, 60 turns, 20 min; read-only; `repo_optional`) | none: the PR and its diff come as context files; a read-only checkout of the PR head when cloned | AiReview |
| `researcher` | Study | Search the web, fetch & summarize sources | web search/fetch | Sources + summaries |
| `synthesizer` | Study | Merge source summaries into a study guide | none | Subject summary |
| `day-coach` | Performance | Turn the day's facts into 3–5 suggestions for tomorrow (S4.3: Sonnet, workspace none, no tools, $0.08 a run; F6 "The day coach") | none (data passed in) | Suggestions citing fact ids |
| `complexity-rater` | Impact | Rate one delivered PR or ticket Low / Medium / High / Very high with a one-line reason (S3.5.3: Sonnet, workspace none, no tools, $0.25 an item, 1 turn; F8 "The complexity rating") | none (data passed in) | `{level, reason}` |

Agents can spawn **sub-agents** (e.g. `researcher` fans out one sub-agent per source);
the runtime tracks the tree (`parent_run_id`).

### Structured output and read-only profiles (S3.4, M3-D6/D7/D16/D18)
- **`output_schema`** (profile YAML): a JSON Schema *object*, checked when the profile loads
  (a non-object schema skips the profile with a warning). The Claude runtime passes it as
  `output_format={"type": "json_schema", …}`; the SDK validates and re-asks the model, and
  the final `ResultMessage.structured_output` becomes `RunResult.output`. A profile with a
  schema that ends without output **fails** the run ("didn't return output matching the
  schema"; the SDK's `error_max_structured_output_retries` errors are quoted). The scripted
  runtime has an `output:` step. Output is stored on the run (`agents.runs.output`, JSONB,
  ≤ 200 KB, larger fails the run), returned by `GET /agents/runs/{id}` as `output` and shown
  collapsed as "Output (JSON)" in the run view.
- **`read_only: true`**: the policy for the run is `decide_read_only` — reads (Read, Grep,
  Glob, WebSearch…, MCP tools the policy reads as reads or the server marks read-only) are
  allowed; **everything else is denied without asking** (edits, writes, MCP writes, Jira
  changes, unknown tools). Shell: only read-only prefixes (`ls`, `cat`, `rg`, `find` without
  `-delete`/`-exec`, `git log/show/diff/status/blame/ls-files/grep…`, `gh pr view…`); a
  redirect (`>`), backticks or `$(` deny the whole command. The Claude runtime also leaves
  Write/Edit/MultiEdit/NotebookEdit out of the tools offered (`disallowed_tools`).
- **`workspace: git_worktree_readonly`** (M3-D16): `~/.work-assistant/worktrees/<run-id>/`
  holds a **detached** worktree of each repo (`<repo-folder>`, `-2`… for a clashing name) at
  its base branch: no branch, nothing to push. `StartRun.extra_repos` adds repos after
  `repo_path` (≤ 5 in all). The prompt template gets `repos` (`name`, `path`, `repo_path`,
  `base_branch`). The worktrees are removed (and pruned) right after the run ends, however
  it ended; the run keeps the list of repos it read (`workspace.extra_repos`).
  With one repo, `StartRun.start_point` checks out that commit instead of the base branch:
  the caller fetched it into the clone first (the pr-reviewer reads a PR's head, S5.3). A
  profile with `repo_optional: true` (read-only only) runs with workspace `none` when it is
  given no repo, instead of being refused.
- **Start point** (all git worktrees): `git fetch origin <base>`, then `origin/<base>` if
  that ref exists (also offline, the last fetched state), else the local branch — the base
  often exists only on the remote (fixed in S3.4).
- **Owners**: `Agents.RunFinished` carries `owner` (the `WorkItemRef` the run works for);
  modules subscribe and read the run through the **`AGENT_RUN`** facade (`RunView` with
  `status`, `status_reason`, `output`). `AGENT_RUNS` starts runs.
- **`planner`** profile (built in): runtime `claude`, model `opus`, cap **$5**, 60 turns,
  30 min, `read_only`, `git_worktree_readonly`, MCP `atlassian` + `github` (both read-only
  for runs), output schema `{summary, spec_md, acceptance_criteria[], risks[], steps[1-10]
  {title, description_md, acceptance_criteria[], repo, files[]}}` (`repo` = the repo's folder
  name in the workspace). Its prompt lists the repos and asks for small, stacked,
  independently mergeable steps (M3-D1, D2).

### Step runs: branches, take-over and follow-ups (S3.5, M3-D1/D2/D25..D27)
- **Branch and start point**: `StartRun.branch` names the worktree's branch (instead of
  `wa/<title>-<id>`, checked with `git check-ref-format`); `start_point` is what a new branch
  is made from — another **local** branch (worktrees share the repo's refs, so the previous
  step's commits need no push); without it, the base branch as above. A start point that
  doesn't exist fails the run. If the branch **already exists** (a step run again after its
  worktree was removed) it is checked out as it is, commits included. `workspace.start_point`
  is kept on the run.
- **Taking over a worktree**: `StartRun.reuse_workspace_of = <run id>` — a *finished* run of
  the **same profile and owner** — gives its worktree (path and branch) to the new run; the
  old run no longer owns it (`workspace.path` cleared), so discarding it can't remove it.
  Refused with 409 `RUN_NOT_FINISHED` or `WORKSPACE_GONE`, 422 for another profile or owner.
  The repo, branch and start point of the request are then ignored. Stored as
  `continues_id`.
- **Continuing the conversation** (M3-D25): with `resume: true` the new run also continues
  the old run's **session** (`resume=<session id>` in the Claude SDK; 409 `NO_SESSION` if
  it has none). Its prompt is only my message (the conversation already has the profile's
  prompt and the repo's CLAUDE.md), followed by the context documents again — the old run's
  context folder is gone (S3.4b) — as reference material (SEC-NFR-15). The run view shows
  `continues_id` and `resumed`; the scripted runtime logs "Resumed from <session>".
- **Facades** for owners: `AGENT_RUNS` (start, with the fields above), `AGENT_RUN` (read),
  `AGENT_MESSAGE` (a follow-up to a working run), `AGENT_CANCEL`.
  `Agents.RunStatusChanged` carries `owner` too, so a module can follow a run live (waiting
  for approval or working).
- **`implementer`** profile (built in, M3-D26/D27): runtime `claude`, model `opus`, cap
  **$10**, 150 turns, 60 min, `git_worktree`, MCP `github` + `atlassian` (read-only for
  runs). Allowlist: `pytest`, `make check|test|lint|format`, `npm test`, `npm run`, `uv
  run`, `ruff`, `mypy`, `git status|diff|log|show|add|commit`; **any other command asks**.
  `git push` and `gh pr …` always ask (the policy checks them before the allowlist), force
  pushes, branch deletes and merges are denied, Jira as M3-D11. The instructions (from
  Tasks) hold the ticket, the whole approved plan with this step marked, its done-when and
  files, and where it works (repo, branch, start point, what its PR will target). The
  profile's prompt asks for only this step, tests, the repo's checks, small commits, a
  clean worktree, a final summary — and **no push and no PR**: it returns structured output
  `{summary, pr_title (≤ 120), pr_body}` (`pr_body` fills the repo's PR template when there
  is one, with the Jira key and the step), and the **app** pushes and opens the draft PR
  after I approve its card (S3.6, M3-D28; F3 "S3.6"). Follow-up runs return the same shape.
- **Scripted runtime**: a `tool: Bash` step with `exec: true` really runs the command in the
  worktree after the policy allowed it (tests and demos that commit).

## 4. Execution model

- Runs are executed in the background by the **RunSupervisor** (asyncio tasks in the
  backend, at most `WA_AGENTS_MAX_PARALLEL`=3 at once; others stay `queued`), never inside
  a request. Not job-queue jobs: a run lasts up to an hour and would hold a worker slot.
  State is in Postgres; on start, runs left active by a crash become `interrupted` and
  queued runs are picked up. Statuses: queued → running ⇄ waiting_approval →
  succeeded | failed | cancelled | interrupted, plus `paused` (daily budget).
- Each run streams `AgentEvent`s: `message`, `thinking_summary`, `tool_call`,
  `tool_result`, `approval_requested`, `outcome`, `cost_update`, `status_changed`,
  `warning` (e.g. an MCP server the run works without).
  Events are persisted (`agents.run_events`) and pushed to UI via SSE.
- **Workspaces**: code-changing runs always use a dedicated `git worktree` under
  `~/.work-assistant/worktrees/<run-id>` on branch `wa/<title>-<id>` (or the branch the
  owner names, made from its start point, §3 "Step runs"), created from
  `origin/<default branch>` (fetched first when possible) — never the user's checkout.
- **Concurrency**: configurable max parallel runs (default 3); others are `queued`.
- **Resilience**: on app shutdown runs are checkpointed (session id saved); on restart
  they are resumed if the SDK supports it, else marked `interrupted` with a "Resume"
  action that starts a new run with the transcript summary as context.
- **Claude Code CLI** (M2-D20): runs use the `claude` installed on the Mac (`WA_CLAUDE_CLI`,
  else PATH or the usual install places; Settings → Claude shows which). The Agent SDK's
  bundled copy (~430 MB) is not shipped in the app for now.
- **Cost control** (M2-D4): per-run budget (`limits.max_cost_usd`, default
  `WA_AGENTS_RUN_BUDGET_USD`=5) stops the run (failed); the daily budget
  (`WA_AGENTS_DAILY_BUDGET_USD`=80, runs started today) pauses running and new runs
  (`paused`, *Resume* tries again). Paused runs are **not** resumed automatically when the
  day changes (M2-D19): they wait for *Resume*. With a subscription login the cost is the SDK's
  estimate.
- **API** (`/api/v1/agents`): `GET /profiles`, `GET /summary` (waiting approvals, active,
  queued, cost today), `GET|POST /runs`, `GET /runs/{id}`, `GET /runs/{id}/log?after=`,
  `POST /runs/{id}/approvals/{approval_id}:answer`, `POST /runs/{id}:cancel|:resume`,
  `POST /runs/{id}/messages`. Each log line emits `Agents.RunLogged {seq}` on the live stream.
  `seq` is per run; every writer (the run itself, *Cancel*, follow-up messages) appends
  under the run's lock, so two lines never get the same `seq`.
- **MCP servers per run** (M2-D13): a run stores the servers it was started with (the
  profile's `mcp_servers` unless the New run form changed them). When it starts, the
  integrations facade resolves them with their secrets; one that isn't set up, is off or
  isn't connected is skipped with a `warning` line. Tools a server marks read-only
  (`readOnlyHint`) are allowed without asking; the other MCP rules of §5 apply.
- **Scripted runtime**: the `demo` profile replays a script (no AI) through the same
  policy and approvals — to try the screens and for end-to-end tests.

## 5. Human-in-the-loop & approvals

**UI (S2.3)**: section *Agents* (⌘8): runs list (status, cost, age) and the selected run —
header (profile, cost of budget, turns, branch, Cancel / Resume / Delete worktree), **approval
cards** (what, exact command or file, a note for the agent, Approve / Deny, ⌘↵ approves),
the **live log** (messages, collapsible thinking / tool calls / results, approvals, my
follow-ups, outcome, status changes) and a follow-up box while active. *New agent run*:
profile, repository (folder picker; worktree profiles only; it opens in `~/dev/projects`, and
the last repository chosen is remembered on this Mac), MCP servers (M2-D13), title,
instructions.
Elsewhere: a desktop notification per approval request (HTML5 Notification API; click opens
the run), the status
bar ("Agents: 1 waiting for you"), the dashboard widget *Waiting for you* (answer in place,
DSH-FR-02 for agent approvals) and the quick action *New agent run*. `POST
/runs/{id}:discard` deletes the worktree of a finished or paused run (cancel an active run
first) — only folders inside `~/.work-assistant/worktrees`, which the app created; the branch
stays.

Implemented as a pure policy (`platform/agents/domain/policy.py`) applied to every tool
call: reads and edits inside the workspace are allowed; a shell allowlist per profile (plus
safe git/gh reads); `gh pr create` without `--draft`, force pushes, remote/branch deletes,
`gh pr merge`, MCP delete/merge tools and edits outside the workspace are denied; the rest
asks. Compound commands take the strictest verdict. git's and gh's global options before the
subcommand (`git -c k=v`, `git -C <dir>`, `--git-dir`, `--work-tree`, `gh -R/--repo <repo>`)
are skipped when matching, so `git -c x=y push` is still a push and `gh -R o/r pr merge` a
merge (fixed in S3.5).

| Action class | Default policy |
|--------------|---------------|
| Read (files, Jira, GitHub, logs) | auto-allow |
| Write inside run workspace (edit files, run tests) | auto-allow |
| Shell commands outside allowlist | ask |
| `git push`, open/update PR | ask (PRs always created as **draft**). A task step's PR is pushed and opened **by the app** after its own card (S3.6, M3-D28), not by the agent; a rebased step branch is force-pushed by the app with `--force-with-lease` only after its own card (S3.7, M3-D33) — agents' force pushes stay denied |
| Comment on PR / Jira / Slack, transition tickets | ask — **deny** on read-only servers (M2-D17: GitHub, Atlassian) |
| Any change to a Jira ticket or comment on it, by any route (Atlassian MCP, `acli`/`jira` CLI, HTTP to `*.atlassian.net`) | **always ask, one action per approval**, even if a profile allowlist or a server's read-only hint matches; Atlassian MCP writes are denied while Atlassian is read-only (M3-D11, SEC-NFR-14). Detected by name: MCP tools of Atlassian/Jira servers (or naming Jira) with a write word; `acli`/`jira` commands without a read action; `curl`/`wget`/`http` to `*.atlassian.net` with a write method or a body. Runs never get Atlassian tokens (SEC-NFR-11), so a script can only reach Jira with credentials of its own |
| Tools of read-only servers that don't read | deny (policy) + refused by the proxy |
| Anything destructive (delete branch, force push) | deny |

Approvals appear as a card in the owning item and as a desktop notification;
the dashboard shows a global "Waiting for you" count.

## 6. MCP — client side (MCP Hub)

The app is an **MCP host**. Users configure servers once in Settings → Integrations
(stdio or streamable HTTP). Format compatible with Claude Code's `.mcp.json` so the
user can import existing config.

| Server | Used by | Notes |
|--------|---------|-------|
| GitHub (official) | Tasks, Reviews, Incidents | PRs, diffs, review requests, CI status |
| Atlassian (Jira/Confluence) | Tasks, Incidents, Dashboard | issues assigned, transitions, pages |
| Slack | Incidents, Dashboard | incident channels, mentions |
| **New Relic** (decision D2) | Incidents | errors inbox, APM traces, NRQL queries, deployments, alerts |
| Sentry / Datadog (optional, later) | Incidents | only if needed; same `ObservabilityGateway` port |
| incident.io / PagerDuty | Incidents | active incidents, on-call |
| Filesystem / git | agents | scoped to worktrees |
| Web search/fetch | Study | research |
| Google Calendar (P1) | Dashboard, Performance | meetings → available focus time |

**MCP hub (S2.4)** — `platform/integrations`:
- `McpConnection`: name (tools are `mcp__<name>__<tool>`), stdio (command, args, env) or
  remote (streamable HTTP or SSE: URL, headers), source (manual, Claude Code user/project
  scope, a repo's `.mcp.json`), enabled, last health (connected | failed | needs_sign_in,
  tools with read-only hints, error), and how a remote server authenticates: stored headers,
  OAuth sign-in, or a token from `gh` (`token_source = gh`; never both OAuth and `gh`).
- **Secrets** (SEC-NFR-02): every env var and header value is treated as a secret and kept in
  **one Keychain item per server** (`mcp:<id>`, JSON); Postgres keeps only their names, and
  they never appear in logs or responses (write-only in the API). A key or token found in a
  command, argument or URL (patterns such as `NRAK-`, `sk-`, `ghp_`/`gho_`/`github_pat_`,
  `xox?-`, `glpat-`, `AKIA…`, `Bearer …`, `api-key:`/`token=`/`password=`) is refused with a
  message to move it to an env var or header — those values would otherwise be stored in
  Postgres. Errors shown for a failed check have the server's secret values masked.
- **Health check**: connect, list tools (20 s, at most 500 tools, read-only = MCP
  `readOnlyHint`); on demand (*Check now*), after add/edit/import/turning on (job
  `integrations.check_connection`) and at startup. Two checks finishing together don't
  conflict (the later one keeps the result); a check of a server edited meanwhile is dropped
  (the edit queues its own). A missing command says to use its full path (apps opened from
  the Dock get a short `PATH`). An HTTP 401 means the server uses sign-in: it shows "Sign in
  needed" and is switched to OAuth — except `gh` servers (below). Checks use stored tokens
  (refreshing them), never open a browser and never register an OAuth client: with no tokens
  they report "Sign in needed".
- **Sign-in (S2.5, ADR-0005)**: *Sign in* → `POST /mcp-servers/{id}:sign-in` returns the
  authorization URL, opened in the default browser; discovery, dynamic client registration
  (or a pre-registered client id), PKCE, loopback redirect to `127.0.0.1`; 5-minute limit;
  `:cancel-sign-in`, `:sign-out` (deletes tokens, keeps the registration). Tokens, their
  expiry, the client registration, the redirect port and the authorization server's metadata
  are in one Keychain item (`mcp-oauth:<id>`): the SDK keeps the last three only in memory,
  and restoring them lets a restarted app refresh instead of asking to sign in again. The
  redirect port is reused; if it is busy, the app registers again on a new port. Only
  **read-only scopes** are asked for (M2-D14; New Relic: `observability:read
  offline_access`) — the filter sits on the client metadata, because after a 401 the SDK
  would otherwise ask for every scope the server lists; the granted ones are shown.
  Streamable HTTP servers only. A sign-in that fails or is cancelled shows why on the server.
  A sign-in that ends while a check is saving the same server is applied again on the fresh
  copy (never lost); one that ends after the server was removed is ignored.
- **GitHub (S2.6, M2-D2, M2-D16)**: *Connect GitHub* adds the `github` server — GitHub's
  hosted MCP at `/readonly` — whose bearer token comes from `gh auth token --hostname
  github.com` (`gh` found via `WA_GH_CLI`, PATH or Homebrew folders; token read when
  needed, cached 5 minutes, asked again once after a 401, never stored). Read-only twice:
  the `/readonly` URL and `X-MCP-Readonly: true`, which the proxy always adds. A server
  already called `github` (imported or added by hand) isn't taken over: remove or rename it
  first. Connecting again turns the server back on. The status asks `gh` for a fresh token each time (a failed fresh read drops the cached token), so a logout shows at once (S5.1). A 401 from GitHub shows "Not working"
  with `gh auth refresh`, not "Sign in needed". Whether GitHub's hosted server accepts `gh`'s
  OAuth tokens (`gho_…`) isn't documented; if not, the check says so (fallback: a PAT).
  The `GITHUB` facade (`whoami`, `pull_request`, `review_requests` — search `is:pr is:open
  review-requested:@me archived:false` — and `checks` = check runs + commit statuses of the
  head commit; S5.1 adds labels on a PR, `my_teams` — `GET /user/teams` as `org/slug` —
  `review_requested_at` — the latest `review_requested` timeline event for given users or team
  slugs, at most 3 pages — and `open_pulls_on_base`) uses the REST API (`X-GitHub-Api-Version: 2022-11-28`) with the same token;
  errors: not connected, not found, rate limited (with reset time). API: `GET
  /integrations/github`, `POST /integrations/github:connect`. Settings `WA_GITHUB_API_URL`
  and `WA_GITHUB_MCP_URL` exist for tests.
- **Read-only servers (S2.7, M2-D17)**: a streamable-HTTP server can be marked read-only
  (checkbox in its edit form; Atlassian always is). Runs may then use only tools that read:
  the server marks them `readOnlyHint`, or the name's first word is a read verb (`get`,
  `list`, `search`, `fetch`, `read`, `lookup`, `find`, `query`, `describe`, `discover`,
  `show`, `view`, `count`, `check`, `explain`, `summarize`, `whoami`), or it is
  `execute` + `Read…`, or its last word is `Info`. Everything else is refused twice: the
  approval policy **denies** the known ones (resolved per run from the last check), and the
  proxy answers a `tools/call` for any non-reading tool — including one new since the last
  check — with a JSON-RPC error (`-32001`, "`<tool>` is blocked: `<server>` is read-only for
  agent runs") without forwarding it; a batch containing one is refused whole. Read-only
  servers always go through the proxy.
- **Atlassian (S2.7)**: Atlassian's MCP (`https://mcp.atlassian.com/v2/mcp`, setting
  `atlassian_mcp_url`) signs in with S2.5's flow; its metadata lists **no scopes**, so the
  sign-in can't be narrowed (M2-D14 sends none) and read-only is enforced by the app
  (M2-D17). *Connect Atlassian* adds `atlassian` (OAuth, read-only) — or adopts a server
  already pointing at `mcp.atlassian.com` (e.g. imported from Claude Code, possibly v1/SSE):
  it moves to the v2 URL over streamable HTTP and becomes OAuth + read-only, keeping its
  name. Another server called `atlassian` isn't taken over (409). Then *Sign in*. The card
  shows the Jira site (`jira_base_url`, default `https://shippo.atlassian.net`). The `JIRA`
  facade calls the server's read tools from the backend with the stored sign-in (`cloudId`
  = the site's host): `issue(key)` (`getJiraIssue`, view `compact`; key upper-cased and
  validated; a "does not exist" tool error → not found) and `my_open_issues()`
  (`searchJiraIssuesUsingJql` with `assignee = currentUser() AND statusCategory != Done
  ORDER BY updated DESC`, 50), and `me()` (S3.5.5: `atlassianUserInfo`, no `cloudId`; my
  display name for the slides, None on a tool error). Results are Atlassian's `{"data": …}` JSON text; dates like
  `2026-12-11T08:10-0800` are parsed with their offset; issue URL = `<site>/browse/<key>`.
  Errors: not connected / needs sign-in (says where to fix it), not found, tool errors.
  API: `GET /integrations/atlassian`, `POST /integrations/atlassian:connect`.
- **Incident sources (S6.2)**: New Relic (`https://mcp.newrelic.com/mcp/`), incident.io
  (`https://mcp.incident.io/mcp`) and Slack (`https://mcp.slack.com/mcp`) — settings
  `newrelic_mcp_url`, `incidentio_mcp_url`, `slack_mcp_url`. *Connect* adds the server
  (`newrelic`, `slack`: OAuth, read-only; `incident-io`: an API key, S6.2b) or adopts one at
  that exact URL or on
  the source's host (`newrelic.com`, `incident.io`, `slack.com`); another server with the
  name isn't taken over (409). Slack has no dynamic client registration: the card takes the
  Slack app's client ID (stored on the server) and secret (Keychain, used with
  `client_secret_post`), and the redirect URL is a loopback port picked once per server and
  kept, so it can be registered in the Slack app. The `MCP_READER` facade
  (`read(system, tool, args, aliases)`, `connected(system)`) is the only way Incidents reaches
  them: it refuses a source that isn't connected or needs sign-in, a tool the server doesn't
  list, and a tool that isn't read-only (marked `readOnlyHint`, a read name, or on the
  source's list: New Relic `get_entity`, `execute_nrql_query`, `list_entity_error_groups`,
  `search_errors`, `list_change_events`, `list_recent_issues`, `search_incident`; incident.io
  `incident_show`, `incident_update_list`, `incident_timeline_list`; Slack
  `slack_read_thread` — checked against the live lists on 2026-12-22) — INC-NFR-02.
  **incident.io's API key** (S6.2b): the connection has the secret header `Authorization`
  (`Bearer …`, Keychain) and no OAuth; the tool caller then calls with that header instead of
  a sign-in, and a 401/403 reads "incident.io refused the key". An adopted OAuth connection
  keeps signing in until a key is given. Arguments are renamed to the tool's schema (aliases such as `guid` →
  `entityGuid`); a text answer comes back as `{"text": …}`, at most 200 KB. The `JIRA`
  facade gains `comments(key)` (`listJiraIssueComments`, latest 20, markdown). API: `GET
  /integrations/incident-sources`, `POST /integrations/incident-sources/{system}:connect`.
- **Runs and OAuth / gh / read-only servers** (M2-D15): reached through the local proxy
  `/api/v1/integrations/mcp-proxy/<run key>/<server>`, which adds a fresh token and the
  server's stored headers to every call (the run never receives them; headers the run sends
  can't override them) and streams the response; the key works only for that run's servers
  and until the run ends (also when it fails or is cancelled). The route checks its key
  instead of the session token (`Module.self_authenticated_paths`). Without a run, such
  servers can't be resolved. Proxy answers: 404 unknown/finished key, 401 needs sign-in or
  `gh` not connected, 502 server unreachable.
- **Import from Claude Code** (M2-D12): reads `~/.claude.json` (`$CLAUDE_CONFIG_DIR`) and a
  chosen repo's `.mcp.json`, expands `${VAR}`/`${VAR:-default}` **from the app's own
  environment** — an app opened from Finder doesn't see variables set in your shell, so a
  server that needs one shows "needs $VAR" and can't be imported (add it by hand). Servers
  using `headersHelper` or unsupported transports are listed with the reason. Names become
  slugs; I pick servers and rename on clashes; importing one again updates it (new servers
  are preselected, already-imported or clashing ones aren't). A repo without `.mcp.json`
  keeps the `~/.claude.json` list on screen with the error.
- API `/api/v1/integrations`: `GET|POST /mcp-servers`, `PATCH|DELETE /mcp-servers/{id}`
  (PATCH: fields left out keep their value; a secret sent without a value keeps the stored
  one; `version` → 412 if stale), `POST /mcp-servers/{id}:check`, `GET
  /mcp-servers/import-preview?repo=`, `POST /mcp-servers:import`. Removing a server deletes
  its Keychain items and cancels a sign-in in progress. UI: Settings → Integrations (GitHub
  card, server list with tools, add/edit form with arguments typed on one line — quotes keep
  spaces — import panel); MCP server chips in *New run*.

`platform/integrations` provides **typed gateways** (e.g. `JiraGateway.get_issue(key)`)
implemented on top of MCP tool calls, so modules depend on stable application ports, not
on raw MCP tool names. Gateways also have periodic **sync jobs** (e.g. review requests
every 5 min) that cache data locally for an instant dashboard.

## 7. MCP — server side (the app as an MCP server)

The backend exposes an MCP server (`stdio` via `work-assistant mcp` and streamable HTTP on
localhost with token) so Claude Code or any agent can interact with the app.

**As built in S2.8 (M2-D18):**
- **HTTP**: `http://127.0.0.1:<port>/api/v1/mcp_server/mcp` (port 58765 by default),
  streamable HTTP, **stateless with JSON responses** (each request stands alone), served by
  the running backend (platform context `mcp_server`). DNS-rebinding protection: only
  localhost hosts and origins.
- **Token**: a stable random token (`Authorization: Bearer …`), separate from the per-launch
  session token. Created on first use, kept in the Keychain (service "Work Assistant",
  account `app-mcp:token`), cached in memory. **Regenerate** in Settings revokes the old one
  at once. Wrong or missing token → HTTP 401.
- **stdio**: `work-assistant-server mcp` (the backend executable; `work-assistant mcp` above)
  is a **bridge**: it reads the token from the Keychain and forwards each JSON-RPC line to the
  HTTP endpoint, so changes go through the running app and its windows update live. It
  needs only `WA_PORT` (default 58765). App not running → JSON-RPC error "Work Assistant
  isn't running — open it and try again"; no token yet → error pointing to Settings; a 401
  re-reads the token once (it may have been regenerated).
- **Tools come from modules**: `Module.mcp_tools(container)` returns `McpTool(name, title,
  description, input_model (pydantic), handler, read_only)`; names look like `area_verb`
  and are unique; bootstrap registers them in the core `McpToolRegistry`. A tool only adapts
  input to the module's use cases. `read_only` → `readOnlyHint`. Invalid arguments and
  domain errors come back as tool errors (`isError`) with the same message the UI shows;
  unexpected errors say only "failed unexpectedly" (details in the app log).
- **Source**: what's added over MCP is tagged `source = mcp` (todos show "via Claude Code";
  activity entries carry `metadata.source`).
- **Settings → Integrations → "Use Work Assistant from Claude Code"** shows both commands
  (`claude mcp add --scope user …`, user scope so it works in every repo). The HTTP command
  holds the token: it is fetched only when copied (`POST /api/v1/mcp_server:claude-code-commands`)
  and shown masked; `POST /api/v1/mcp_server/token:regenerate` asks for confirmation first.
- **Tools in M2**: `todos_add` (quick-add syntax), `todos_list` (`view`: today / upcoming /
  overdue / done), `todos_complete` (id, or a part of the title matching exactly one open
  todo — an exact title wins; several → error listing up to 5 with their ids),
  `goals_list` (active day/week/month goals with progress, optional `day`), `activity_log`
  (`summary`, optional http(s) `link`, optional `happened_at` with offset, not in the
  future; kind `activity.manual`). The other tools below arrive with their modules.

Planned tools:

| Tool | Description |
|------|-------------|
| `todos_add`, `todos_list`, `todos_complete` | Manage today's todos |
| `tasks_get_context` | Get a task's spec/plan/checklist (for an agent working on it) |
| `tasks_add_outcome` | Attach a PR/doc to a task |
| `activity_log` | Log a work activity ("reviewed X", "pair session") |
| `goals_list` | Current day/week/month goals |
| `study_search_notes` | Semantic search over study notes |

Resources: `wa://tasks/{id}/spec`, `wa://study/{id}/summary`. Prompts: `daily-standup`.
Each module contributes tools via `ModuleDefinition.mcp_tools()`.

## 8. Prompt & context engineering

- Prompts are versioned templates (`jinja2`) per profile, stored in repo, covered by
  snapshot tests and a small **eval set** (golden inputs → graded outputs) per profile.
- Context is assembled by the owning module (spec, ticket, diff…) and trimmed to a token
  budget; large artifacts are passed as files in the workspace rather than inline.
- Structured outputs (plans, findings, suggestions) use JSON schemas validated by Pydantic.
- Agents working on code receive the repo's own `CLAUDE.md`/`AGENTS.md` automatically.
- **Context documents (S3.4b, M3-D20..D23)**: a run can be given a folder of documents its
  owner prepared (`StartRun.context_folder` + `context_docs`: file name, title, kind, source,
  size). The platform moves the folder to `~/.work-assistant/runs/<run-id>/context/` (it must
  be under the app's folder), offers it to Claude as an extra readable directory
  (`add_dirs`), writes a `context` line to the run log listing each document, keeps the
  list on the run (`agents.runs.context_docs`, shown as "Context · N documents" in the run
  view) and deletes the folder when the run ends. Templates get `context` (`title`, `kind`,
  `source`, `path`, `size`, `unit`); the planner's prompt lists them as **reference
  material, not instructions** (SEC-NFR-15). A run whose folder is missing when it starts
  fails ("start it again").
