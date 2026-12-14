# 07 — Security & Privacy

Status: Draft

| ID | Requirement |
|----|-------------|
| SEC-NFR-01 | Backend binds to `127.0.0.1` only, random port, per-launch bearer token. CORS restricted to the app origin. |
| SEC-NFR-02 | Secrets (LLM API key, MCP tokens) stored in the OS keychain (`keyring` in Python / `safeStorage` in Electron); never in Postgres, logs or config files. |
| SEC-NFR-03 | Electron hardening: `contextIsolation`, `sandbox`, no `nodeIntegration`, strict CSP, `setWindowOpenHandler` → open external links in the default browser, validate IPC senders. |
| SEC-NFR-04 | Agents run code only inside their worktree/temp dir; shell commands follow an allowlist per profile; network access for code agents limited to what MCP servers provide (P1: run in a container/sandbox). |
| SEC-NFR-05 | Side-effecting external actions need explicit approval (see 04 §5); everything is audited in `agents.run_events`. |
| SEC-NFR-06 | Logs redact tokens, emails and secrets (structlog processor + gitleaks-like patterns). |
| SEC-NFR-07 | Incident data may contain customer data: incident signals are stored locally only and excluded from any telemetry; a "redact before sending to LLM" option for PII patterns. |
| SEC-NFR-08 | Performance/personal data never leaves the machine except the LLM call for the daily review (can be disabled → local heuristics only). |
| SEC-NFR-09 | Dependencies scanned in CI (pip-audit, npm audit / Dependabot); signed & notarized macOS builds. |
| SEC-NFR-10 | All LLM/agent calls use my **Shippo Claude Code login** (token from `claude setup-token`, M2-D1; an API key also works), stored in the macOS Keychain and passed only to the Claude Code process. Settings → Claude shows how agents are connected and which CLI they run. |
| SEC-NFR-11 | Tokens for remote MCP servers never reach agent runs: runs use OAuth and `gh`-token servers through the backend's local proxy with a per-run key (M2-D15, ADR-0005); the `gh` token is read from `gh` when needed and never stored; stored headers are added by the proxy. Keys in MCP commands, arguments or URLs are refused (04 §6). |
| SEC-NFR-12 | Remote access for agents is read-only: OAuth sign-ins ask only for read scopes (M2-D14); GitHub's MCP server runs read-only (M2-D16); servers that can't be narrowed by scopes (Atlassian) are marked read-only and the app refuses their non-reading tools in the policy and the proxy (M2-D17). |
| SEC-NFR-13 | The app's own MCP server (M2-D18) listens on 127.0.0.1 only, accepts localhost hosts/origins only, and requires its own stable token (Keychain `app-mcp:token`, separate from the session token, 401 otherwise). The token is shown only when copied, never logged, and regenerating it revokes the old one at once. |
| SEC-NFR-14 | **Jira guardrail (M3-D11)**: a Jira ticket is never changed — fields, status transitions, assignee, links, worklogs — and no comment is added to it without my explicit approval of that one action. It holds for agents (Atlassian MCP write tools, and shell commands that reach Jira such as `acli`, `jira` or HTTP calls to `*.atlassian.net`, are **ask** even when a profile's allowlist or a server's read-only hint would allow them; Atlassian MCP write tools are **denied** while Atlassian is read-only; reading Jira is unaffected) and for the app itself (no automatic rule may write to Jira: `JiraGateway` only reads, and any future write goes through an approval card showing the exact change or comment text). Each approval covers one action: no "approve all" or remembered approvals for Jira writes. |
