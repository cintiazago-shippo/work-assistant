# Plan — M2 Agents platform

Status: **Done** (2026-12-14, PRs #30–#40; approved 2026-12-09) · Milestone: M2 (specs/12-roadmap.md)

Goal: agents that work for me, under my control. Exit criterion from the roadmap:
*can run a profile against a worktree and approve a side effect*.

Specs: 04 Agents & MCP, 07 Security, ADR-0002 (Claude Agent SDK behind a port),
01 Architecture (platform contexts), 05 API conventions.

## Decisions for M2 (2026-12-09)
| # | Topic | Decision |
|---|-------|----------|
| M2-D1 | Claude access | **My Claude Code login** (Shippo subscription), not an API key: I run `claude setup-token` once and paste the token in Settings → Claude. It is stored in the macOS Keychain and given to the agent runtime as `CLAUDE_CODE_OAUTH_TOKEN`. Updates decision D1 / SEC-NFR-10 ("company API key"). |
| M2-D2 | GitHub | **Reuse my `gh` login**: the token comes from `gh auth token` when a run starts (never stored by the app). Agents push with my existing git credentials. |
| M2-D3 | Jira / Confluence | **Atlassian remote MCP with OAuth** (`https://mcp.atlassian.com/v2/mcp`): the app signs me in through the browser (OAuth 2.1 + PKCE, redirect to `127.0.0.1`), keeps the tokens in the Keychain and refreshes them. |
| M2-D4 | Budget | Daily cap **$80**, per run **$5** by default (profile can override). With a subscription the dollar figure is the SDK's *estimate* — it guards against runaway runs and quota use, it is not a bill. Reaching a cap pauses runs and notifies me. |
| M2-D5 | Where agents live | `platform/agents` (runs, events, approvals, profiles) and `platform/integrations` (MCP connections, secrets, gateways): platform contexts, always on, used by feature modules through their `api.py`. |
| M2-D6 | Runtime | Claude Agent SDK (Python), which bundles the Claude Code CLI. One `ClaudeSDKClient` per run, executed by the job worker, never in a request. Approvals are the SDK's `can_use_tool` callback. |
| M2-D7 | Approval policy (04 §5) | Reads: allowed. Edits and tests inside the run's worktree: allowed. Shell outside the profile's allowlist, `git push`, opening/updating a PR (always draft), comments, ticket transitions: **ask**. Destructive (force push, delete branch, `rm -rf` outside the worktree): **deny**. |
| M2-D8 | Workspaces | Code runs get a fresh `git worktree` under `~/.work-assistant/worktrees/<run-id>` on branch `wa/<slug>` from the repo's default branch; never my checkout. Removed when I discard the run (kept while a PR is open). |
| M2-D9 | First profile | A platform profile **`general`** (do what the instructions say in a worktree, ask before side effects), started from a "New agent run" dialog. Module profiles (planner, implementer, pr-reviewer…) arrive with their modules (M3+). |
| M2-D10 | App MCP server | `work-assistant mcp` (stdio) for Claude Code, plus streamable HTTP on `127.0.0.1` with a **stable MCP token** (Keychain, not the per-launch session token). Tools in M2: `todos_add`, `todos_list`, `todos_complete`, `goals_list`, `activity_log`. Settings shows the snippet to paste into Claude Code. |
| M2-D11 | OAuth for remote MCP (2026-12-09) | **Every remote MCP server that uses OAuth** (New Relic, Atlassian, …) signs in through the app, not only Atlassian: discovery, dynamic client registration (or a pre-registered client id), PKCE, loopback redirect to `127.0.0.1`, refresh. Tokens and client registrations live in the Keychain. Claude Code's own tokens are not reused. Arrives right after the hub (S2.5), before the gateways. ADR-0005. |
| M2-D12 | Import from Claude Code (2026-12-09) | **Copy once**: the app reads `~/.claude.json` (user and per-project servers) and a repo's `.mcp.json`, I pick the servers, and their config is saved in the app. Secret values (all `env` and `headers` values) go to the Keychain; Postgres keeps only their names. Re-import to pick up changes. |
| M2-D13 | MCP servers per run (2026-12-09) | The profile's `mcp_servers` are preselected in the New run form, and I can add or remove any connected server for that run. A requested server that isn't connected is skipped with a warning line in the run log. |
| M2-D14 | OAuth scopes (2026-12-10) | **Read-only**: the app asks for the scopes a server lists that only read, plus offline access (New Relic: `observability:read offline_access`). |
| M2-D15 | OAuth tokens and runs (2026-12-10) | **Local proxy**: runs reach OAuth servers through the backend on 127.0.0.1 with a per-run key; the backend adds a fresh token to each call, so long runs keep working and tokens never reach the Claude process. |
| M2-D16 | GitHub MCP for runs (2026-12-11) | **Read-only**: GitHub's hosted MCP server at its `/readonly` URL plus `X-MCP-Readonly: true` from the proxy; runs read PRs, issues, code and checks; pushes stay with git in the worktree. |
| M2-D17 | Read-only enforced by the app (2026-12-11) | Servers that can't be limited by scopes (Atlassian lists none) are marked **read-only**: runs may use only tools that read (`readOnlyHint` or a read verb); the approval policy denies the rest and the proxy rejects their calls. |
| M2-D18 | App MCP server (2026-12-11) | Streamable HTTP (stateless, JSON) on the running backend with a stable Keychain token (regenerable); stdio = a bridge to it (`work-assistant-server mcp`); `activity_log` records `activity.manual`; things added over MCP are tagged `source = mcp`. |
| M2-D19 | No automatic resume (2026-12-11) | Runs paused by the daily budget stay paused when the day changes; *Resume* restarts them. |
| M2-D20 | Claude CLI not bundled yet (2026-12-11) | Runs use the `claude` installed on the Mac; the SDK's bundled copy is not shipped. |

## Slices (one PR each, in order)

| # | Slice | Contents | Requirements | Done when |
|---|-------|----------|--------------|-----------|
| S2.1 | Agent runs core | `platform/agents`: `AgentRun` aggregate (queued → running → waiting_approval → succeeded / failed / cancelled / interrupted), append-only `run_events`, `Approval`; `AgentProfile` (YAML + Jinja prompt); `AgentRunnerPort` with a **scripted fake runner**; job `agents.execute_run` with max 3 parallel runs; daily/per-run budget; API: start, list, get + events, approve/deny, cancel, follow-up message; events on the live stream | 04 §1–5, SEC-NFR-05 | With the fake runner: a run asks for approval, I approve over the API, it finishes; budget pauses runs; restart marks running runs `interrupted` |
| S2.2 | Claude Agent SDK adapter | `ClaudeSdkRunner`: options from profile (tools, allowlist, MCP servers, limits), `can_use_tool` → policy M2-D7 → approval wait, messages/tool calls/costs → run events, cancel, session id saved; worktree manager (M2-D8); Settings → Claude: paste the setup token (Keychain via `keyring`), "Test connection"; PyInstaller includes the bundled CLI | 04 §4–5, SEC-NFR-02, 04, 10 | Locally against my login: a `general` run in a worktree edits a file, asks before `git push`, I approve, the branch is pushed |
| S2.3 | Agent run UI | Runs drawer (all runs, status, cost); run view with the **live log** (messages, tool calls collapsed, results), **approval cards** (approve / deny with a note), cancel, follow-up message; "New agent run" dialog (profile, repo, instructions); desktop notification + "Waiting for you" count (status bar, dashboard widget) | 04 §5, DSH-FR-02 (count) | E2E with the fake runner: start → approval card → approve → done; notification fired |
| S2.4 | MCP hub + Integrations settings | `platform/integrations`: `McpConnection` (stdio / streamable HTTP / SSE; auth none, secrets, or OAuth), secrets in the Keychain (M2-D12), **import from Claude Code** with a preview to pick servers (M2-D12), health check (connect + list tools, with read-only hints), facade for agents; Settings → Integrations (list, add/edit, import, check now, enable/disable, remove, tools); New run form: MCP servers to use (M2-D13) | 04 §6, SEC-NFR-02 | My Claude Code MCP servers are imported; servers without OAuth show "connected" with their tool count; OAuth ones (New Relic) show "Sign in needed"; a run started with an extra server can call its tools |
| S2.5 | MCP OAuth sign-in | Generic OAuth 2.1 for remote MCP servers (M2-D11) on the MCP SDK's `OAuthClientProvider` with Keychain token storage; "Sign in" opens the browser, the loopback callback finishes it; refresh; "Sign out"; runs get a fresh access token; ADR-0005 | 04 §6, SEC-NFR-02 | New Relic: Sign in → browser → back "connected" with its tool count; a `general` run with `newrelic` answers an NRQL question |
| S2.6 | GitHub gateway | GitHub connection from `gh auth token` (status in Integrations); GitHub MCP for runs; `GitHubGateway` port (get PR, list my review requests, PR checks) for M3/M5 | 04 §6 | Integrations shows GitHub connected as me; a run can read a PR through MCP |
| S2.7 | Atlassian gateway | Atlassian remote MCP (`https://mcp.atlassian.com/v2/mcp`) connected with S2.5's sign-in; `JiraGateway` (get issue, my open issues); Atlassian MCP for runs | 04 §6 | "Connect Atlassian" opens the browser, comes back connected; `get_issue("CET-88")` works |
| S2.8 | App MCP server | `Module.mcp_tools()`; MCP server over stdio (`work-assistant mcp`) and HTTP (stable token); todos/goals/activity tools; Settings snippet for Claude Code | 04 §7 | From Claude Code: "add a todo: review CET-88 tomorrow" appears in the app live |

Exit criterion is met at S2.2 + S2.3; S2.4–S2.8 complete the milestone.

## Spec updates in these slices
- 00/07: D1 and SEC-NFR-10 become "Claude Code login (subscription token), or a company API key" (M2-D1).
- 04: approval policy details (M2-D7), workspaces (M2-D8), budget semantics (M2-D4), the `general` profile.
- ADR-0005: OAuth for remote MCP servers in the backend (M2-D3).

## Risks and checks
- **Subscription use**: Anthropic's terms allow the Claude Code login for ordinary individual use of Claude Code and the Agent SDK; heavy parallel runs count against my Shippo plan's limits. If Shippo's admins restrict tokens, the adapter also accepts an API key (one setting).
- **Packaging**: the SDK's bundled CLI (~430 MB, per architecture) is **not** shipped; runs use the installed `claude` (M2-D20, 2026-12-11: "not yet").
- **GitHub remote MCP with a `gh` token**: verified first in S2.5; fallback is the local `github-mcp-server` binary with the same token.

## Not in M2
Module profiles and their outcomes (Tasks M3, Incidents M3, Reviews M5, Study M7),
sub-agent trees in the UI (data model only), eval sets per profile (with the profiles),
Slack / incident.io / New Relic gateways (with Incidents), sandboxed runs (P1).
