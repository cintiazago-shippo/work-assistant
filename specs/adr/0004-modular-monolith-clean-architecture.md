# ADR-0004: Modular monolith with Clean Architecture per module

- Status: Accepted
- Date: 2026-12-08

## Context
The app will grow with new sections over time. It's a single-user desktop app, so
microservices would add cost without benefit.

## Decision
- One backend process, split into modules (bounded contexts), each with
  domain / application / infrastructure / interface layers.
- Modules communicate only via events (outbox + in-process bus) or public facades.
- Each module owns a DB schema; a `ModuleDefinition` registers everything the module adds
  (routes, jobs, agent profiles, MCP tools, dashboard widgets, search).
- Rules enforced with import-linter and architecture tests.

## Consequences
+ New sections plug in without editing existing ones.
+ Modules could be extracted later if ever needed.
− Some ceremony (ports, mappers) for simple CRUD modules — accepted; Todos may use a
  thinner application layer but keeps the same folder structure.
