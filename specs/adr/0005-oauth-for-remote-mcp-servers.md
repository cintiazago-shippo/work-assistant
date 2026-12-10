# ADR-0005: The app signs in to remote MCP servers itself, and runs use them through a local proxy

- Status: Accepted
- Date: 2026-12-10
- Decisions: M2-D11, M2-D14, M2-D15 (`docs/plans/M2-agents-platform.md`)

## Context
Remote MCP servers that agents need (New Relic, Atlassian, …) use OAuth 2.1: discovery of
protected-resource and authorization-server metadata, dynamic client registration, PKCE,
short-lived access tokens with refresh tokens. Claude Code already holds tokens for some of
them, but in its own Keychain item, for its own client registration; the app can't (and
shouldn't) reuse them. Agent runs can last longer than an access token (New Relic: about an
hour), and putting tokens into the agent's process would widen who can read them.

## Decision
- **Sign-in in the app** with the MCP Python SDK's `OAuthClientProvider`: discovery,
  dynamic client registration (or a pre-registered client id), PKCE S256, public client
  (`none`), redirect to a loopback listener on `127.0.0.1` that is open only while signing
  in (RFC 8252). The authorization URL opens in the default browser.
- **Read-only scopes** (M2-D14): the client metadata filters any scope list — including the
  one the SDK picks from server metadata after a 401 — to scopes that read, plus offline
  access and OpenID identity scopes.
- **One Keychain item per connection** (`mcp-oauth:<id>`): tokens, their expiry, the client
  registration, the redirect port and the authorization server metadata. The SDK keeps the
  last three only in memory; restoring them lets a restarted app refresh instead of asking
  to sign in again.
- **Local proxy for runs** (M2-D15): a run gets
  `http://127.0.0.1:<port>/api/v1/integrations/mcp-proxy/<run key>/<server>`. The backend
  forwards each request with a fresh token and streams the response (streamable HTTP, SSE
  stream, `Mcp-Session-Id`). The key is random, opens only that run's servers, and stops
  working when the run ends. The route is exempt from the session token (it checks its own
  key) through `Module.self_authenticated_paths`.
- Checks never open a browser and never register a client: no tokens → "Sign in needed".

## Consequences
+ Long runs keep working across token expiry; tokens stay in the backend and the Keychain.
+ One flow for every OAuth MCP server; Atlassian (S2.7) only adds its gateway.
+ Read-only by default: an agent can query New Relic, not change alerts or dashboards.
− The app depends on two SDK internals (`OAuthClientProvider._initialize`, the context's
  metadata fields); the fake OAuth server tests (registration, PKCE, refresh after restart,
  expiry mid-session through the proxy) catch a change when the SDK is upgraded.
− Legacy SSE servers can't sign in (streamable HTTP only).
− A server that lists no read scope gets its default scopes.
