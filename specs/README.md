# Work Assistant — Specifications

This folder is the **source of truth** for what Work Assistant does and how it is built.
We follow **Spec-Driven Development (SDD)**: every feature starts as a spec here, is
reviewed, and only then implemented (by a human or an AI agent). Code that contradicts
a spec is a bug in either the code or the spec — fix one of them, never leave them diverged.

## Index

### Foundation
| # | Spec | What it covers |
|---|------|----------------|
| 00 | [Vision & Scope](00-vision-and-scope.md) | Problem, goals, non-goals, personas, success metrics |
| 01 | [Architecture](01-architecture.md) | Clean architecture, modular monolith, process model, extension points |
| 02 | [Tech Stack](02-tech-stack.md) | Python / React / Electron / Postgres choices and libraries |
| 03 | [Domain Model](03-domain-model.md) | Bounded contexts, shared kernel, entities, domain events |
| 04 | [Agents & MCP](04-agents-and-mcp.md) | Agent runtime, agent profiles, MCP client + the app's own MCP server |
| 05 | [API Conventions](05-api-conventions.md) | REST + streaming contracts, errors, pagination, codegen |
| 06 | [Data & Persistence](06-data-and-persistence.md) | Postgres layout, migrations, jobs queue, search |
| 07 | [Security & Privacy](07-security-and-privacy.md) | Secrets, local-only data, agent sandboxing, permissions |
| 08 | [UX & Design System](08-ux-and-design-system.md) | Navigation, layout, shortcuts, command palette |

### Features (one bounded context each)
| # | Spec | Section in the app |
|---|------|--------------------|
| F1 | [Dashboard](features/F1-dashboard.md) | Home: everything used most, one glance |
| F2 | [Incidents & Bugs](features/F2-incidents.md) | Bug / incident analysis |
| F3 | [Tasks](features/F3-tasks.md) | Implement a new task with agents, track outcomes (PRs, docs) |
| F4 | [Code Reviews](features/F4-code-reviews.md) | Review queue + AI-assisted reviews |
| F5 | [Study](features/F5-study.md) | Research subjects with agents, summaries of sources |
| F6 | [Performance & Goals](features/F6-performance.md) | End-of-day review, suggestions, day/week/month goals |
| F7 | [Todos](features/F7-todos.md) | Simple, fast daily todo list |
| F8 | [Impact](features/F8-impact.md) | What I delivered and how complex it was; present it to my manager or export a deck |

### Process
| # | Spec | What it covers |
|---|------|----------------|
| 10 | [AI-Driven Development](10-ai-driven-development.md) | How we build this app with agents: SDD loop, CLAUDE.md, review gates |
| 11 | [Testing & Quality](11-testing-and-quality.md) | Test pyramid, fitness functions, CI |
| 12 | [Roadmap](12-roadmap.md) | Milestones, delivery order and status |
| — | [Plans](../docs/plans/) | One plan per milestone (decisions `M<n>-D<k>`, slices, done-when) |
| — | [ADRs](adr/) | Architecture Decision Records |
| — | [Feature spec template](templates/feature-spec-template.md) | Copy this to add a new section |

## Conventions

- **Requirement IDs**: `<CTX>-FR-<n>` (functional) and `<CTX>-NFR-<n>` (non-functional),
  e.g. `INC-FR-03`. Tests and PRs reference these IDs.
- **Acceptance criteria** use Given / When / Then and are written so they can become tests.
- **Priority**: `P0` (MVP), `P1` (soon after MVP), `P2` (later / nice to have).
- **Status** header on each spec: `Draft` → `Reviewed` → `Implementing` → `Done`.
- Specs describe *what* and *why*; they only prescribe *how* where it is an architectural
  constraint (see 01, 03, 04).
- Changing behavior = change the spec in the same PR; decisions a spec didn't cover are written
  into it in the same PR (10 §1).
- Closing a milestone = a docs PR that brings every README up to date (10 §5).
- Feature specs for pages not built yet end with a **Design preview** (PNG in
  `features/images/`): a demo for planning; the requirements win where they differ.
