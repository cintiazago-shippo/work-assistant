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
| `incident-investigator` | Incidents | Gather signals (logs, errors, deploys), form hypotheses | newrelic, github, slack, incident.io | Hypotheses + timeline |
| `bug-reproducer` | Incidents | Write a failing test reproducing a bug | fs (worktree), bash | Test + report |
| `pr-reviewer` | Reviews | Review a PR diff for correctness, security, style | github (read), fs | AiReview findings |
| `researcher` | Study | Search the web, fetch & summarize sources | web search/fetch | Sources + summaries |
| `synthesizer` | Study | Merge source summaries into a study guide | none | Subject summary |
| `day-coach` | Performance | Analyze activity, suggest improvements | none (data passed in) | Suggestions |

Agents can spawn **sub-agents** (e.g. `researcher` fans out one sub-agent per source);
the runtime tracks the tree (`parent_run_id`).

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
  `~/.work-assistant/worktrees/<run-id>` on branch `wa/<title>-<id>`, created from
  `origin/<default branch>` (fetched first when possible) — never the user's checkout.
- **Concurrency**: configurable max parallel runs (default 3); others are `queued`.
- **Resilience**: on app shutdown runs are checkpointed (session id saved); on restart
  they are resumed if the SDK supports it, else marked `interrupted` with a "Resume"
  action that starts a new run with the transcript summary as context.
- **Cost control** (M2-D4): per-run budget (`limits.max_cost_usd`, default
  `WA_AGENTS_RUN_BUDGET_USD`=5) stops the run (failed); the daily budget
  (`WA_AGENTS_DAILY_BUDGET_USD`=80, runs started today) pauses running and new runs
  (`paused`, *Resume* tries again). With a subscription login the cost is the SDK's
  estimate.
- **API** (`/api/v1/agents`): `GET /profiles`, `GET /summary` (waiting approvals, active,
  queued, cost today), `GET|POST /runs`, `GET /runs/{id}`, `GET /runs/{id}/log?after=`,
  `POST /runs/{id}/approvals/{approval_id}:answer`, `POST /runs/{id}:cancel|:resume`,
  `POST /runs/{id}/messages`. Each log line emits `Agents.RunLogged {seq}` on the live stream.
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
profile, repository (folder picker; worktree profiles only), title, instructions.
Elsewhere: a desktop notification per approval request (click opens the run), the status
bar ("Agents: 1 waiting for you"), the dashboard widget *Waiting for you* (answer in place,
DSH-FR-02 for agent approvals) and the quick action *New agent run*. `POST
/runs/{id}:discard` deletes a finished run's worktree (the branch stays).

Implemented as a pure policy (`platform/agents/domain/policy.py`) applied to every tool
call: reads and edits inside the workspace are allowed; a shell allowlist per profile (plus
safe git/gh reads); `gh pr create` without `--draft`, force pushes, remote/branch deletes,
`gh pr merge`, MCP delete/merge tools and edits outside the workspace are denied; the rest
asks. Compound commands take the strictest verdict.

| Action class | Default policy |
|--------------|---------------|
| Read (files, Jira, GitHub, logs) | auto-allow |
| Write inside run workspace (edit files, run tests) | auto-allow |
| Shell commands outside allowlist | ask |
| `git push`, open/update PR | ask (PRs always created as **draft**) |
| Comment on PR / Jira / Slack, transition tickets | ask |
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
  tools with read-only hints, error). **Secret values** (every env var and header) are in the
  Keychain (`mcp:<id>`), never in Postgres, logs or responses (SEC-NFR-02); keys found in a
  command, argument or URL are refused.
- **Health check**: connect, list tools (20 s); on demand (*Check now*), after add/edit/import
  (job `integrations.check_connection`) and at startup. An HTTP 401 means the server uses
  sign-in (OAuth). Checks use stored tokens (refreshing them) and never open a browser.
- **Sign-in (S2.5, ADR-0005)**: *Sign in* → `POST /mcp-servers/{id}:sign-in` returns the
  authorization URL, opened in the default browser; discovery, dynamic client registration
  (or a pre-registered client id), PKCE, loopback redirect to `127.0.0.1`; tokens in the
  Keychain (`mcp-oauth:<id>`); 5-minute limit; `:cancel-sign-in`, `:sign-out`. Only
  **read-only scopes** are asked for (M2-D14; New Relic: `observability:read
  offline_access`); the granted ones are shown. Streamable HTTP servers only.
- **GitHub (S2.6, M2-D2, M2-D16)**: *Connect GitHub* adds the `github` server — GitHub's
  hosted MCP at `/readonly` — whose bearer token comes from `gh auth token` (read when needed,
  cached minutes, never stored). The proxy always adds `X-MCP-Readonly: true`. The
  `GITHUB` facade (`whoami`, `pull_request`, `review_requests`, `checks`) uses the REST API
  with the same token. API: `GET /integrations/github`, `POST /integrations/github:connect`.
- **Runs and OAuth / gh servers** (M2-D15): reached through the local proxy
  `/api/v1/integrations/mcp-proxy/<run key>/<server>`, which adds a fresh token to every
  call; the key works only for that run's servers and until the run ends.
- **Import from Claude Code** (M2-D12): reads `~/.claude.json` (`$CLAUDE_CONFIG_DIR`) and a
  chosen repo's `.mcp.json`, expands `${VAR}`/`${VAR:-default}`; I pick servers (rename on
  clashes); importing one again updates it.
- API `/api/v1/integrations`: `GET|POST /mcp-servers`, `PATCH|DELETE /mcp-servers/{id}`,
  `POST /mcp-servers/{id}:check`, `GET /mcp-servers/import-preview?repo=`,
  `POST /mcp-servers:import`. UI: Settings → Integrations; MCP server chips in *New run*.

`platform/integrations` provides **typed gateways** (e.g. `JiraGateway.get_issue(key)`)
implemented on top of MCP tool calls, so modules depend on stable application ports, not
on raw MCP tool names. Gateways also have periodic **sync jobs** (e.g. review requests
every 5 min) that cache data locally for an instant dashboard.

## 7. MCP — server side (the app as an MCP server)

The backend exposes an MCP server (`stdio` via `work-assistant mcp` and streamable HTTP on
localhost with token) so Claude Code or any agent can interact with the app:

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
