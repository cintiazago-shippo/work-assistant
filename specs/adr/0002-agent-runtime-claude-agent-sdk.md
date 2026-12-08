# ADR-0002: Agent runtime behind a port, Claude Agent SDK as default adapter

- Status: Accepted
- Date: 2026-12-08

## Context
Several modules need autonomous agents (implement code, investigate incidents, review PRs,
research). We want tool use, MCP support, sub-agents, permission hooks and streaming —
and we do not want to couple domain logic to one vendor.

## Decision
- Define `AgentRunnerPort` and `LlmPort` in `platform/agents/application`.
- Implement the default adapter with the **Claude Agent SDK (Python)**, which provides the
  agent loop, built-in file/bash tools, MCP client, sub-agents and permission callbacks
  (used to implement our approval policy).
- Agent behavior is configured via declarative **AgentProfiles** (YAML + prompt templates).

## Consequences
+ Swap or add providers without touching feature modules.
+ Approvals implemented once in the adapter's permission hook.
− Some SDK features (session resume) may not map 1:1 to other providers; port exposes
  capability flags.
