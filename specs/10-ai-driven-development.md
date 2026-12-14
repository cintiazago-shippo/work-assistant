# 10 — AI-Driven Development Workflow

Status: Draft

How we build Work Assistant itself with AI agents (Claude Code), safely and fast.

## 1. The SDD loop

```
 Spec (specs/)  →  Plan  →  Implement (small slices)  →  Verify  →  Review  →  Merge
     ▲                                                                       │
     └──────────────── update spec if behavior changed ◀─────────────────────┘
```

1. **Spec** — feature spec exists with requirement IDs and acceptance criteria (status `Reviewed`).
2. **Plan** — the agent writes `docs/plans/<feature>-<slice>.md`: files to touch, layers,
   tests to write first, migration impact. Human approves the plan.
3. **Implement** — one vertical slice at a time (domain → application → infrastructure →
   interface → UI), **tests first** for domain and use cases.
4. **Verify** — `make check` (lint, types, import-linter, unit, integration, contract tests)
   must pass locally before a PR.
   **Specs stay current**: every decision the spec didn't cover — behaviour, limits, defaults,
   error handling, UX details, settings, test tooling — is written into the relevant spec
   (feature spec, 01–11, or an ADR for architecture) in the same PR. Milestone decisions also
   go in the plan's decisions table. The PR's "Decisions not in the spec" section lists what
   was added and where; a decision recorded only in a PR description is a bug.
5. **Review** — PR template links requirement IDs; AI pre-review + human review.
6. **Merge** — squash with Conventional Commit message; spec status updated.

## 2. Context files for agents
| File | Purpose |
|------|---------|
| `CLAUDE.md` (root) | Project map, commands, architecture rules, do/don't list. Kept < 200 lines. |
| `backend/CLAUDE.md`, `desktop/CLAUDE.md` | Layer-specific conventions & examples. |
| `specs/**` | What to build (source of truth). |
| `docs/plans/**` | Approved implementation plans per slice. |
| `.claude/commands/` | Reusable slash commands: `/spec-new`, `/plan-slice`, `/implement-slice`, `/verify`, `/new-module`. |
| `.claude/agents/` | Sub-agents: `architect-reviewer` (checks layering/ADR compliance), `test-writer`, `spec-checker` (code vs acceptance criteria). |
| `.mcp.json` | MCP servers used while developing (GitHub, Atlassian, Postgres read-only, Playwright). |

## 3. Guardrails
- Architecture rules are **executable** (import-linter, architecture tests) so agents get
  fast, objective feedback instead of relying on prompts.
- Hooks: format + lint on edit; block edits to `migrations/` already merged;
  block committing secrets (gitleaks).
- Agents never push to `main`; branches `feat/<module>-<slice>`; PRs small (< ~400 lines diff).
- Each PR lists: requirement IDs covered, tests added, spec changes.
- Scaffolding generator (`make new-module name=<name>`) creates a module skeleton that already
  satisfies the architecture rules — agents start from correct structure.

## 4. Definition of Done
- [ ] Acceptance criteria covered by tests (IDs referenced in test names/docstrings)
- [ ] `make check` green; coverage on domain/application ≥ 90 %
- [ ] OpenAPI client regenerated, no drift
- [ ] Every decision the spec didn't cover is now written in the spec (section named in the PR)
- [ ] Spec status/changelog updated; ADR added if an architectural decision was made
- [ ] UI: keyboard accessible, empty/error/loading states

## 5. Closing a milestone
When the last slice of a milestone is merged (rule from 2026-12-14), one docs PR —
`docs/close-m<N>`, made with the `finish-milestone` skill — brings the documentation up to
what the app does now:
- [ ] Root `README.md`: status line, "What works today", first-run steps, commands.
- [ ] Every sub README (`backend/`, `desktop/`, `specs/`, `specs/adr/`, …): layout, modules
      and contexts, settings / environment variables, scripts, anything the milestone changed.
- [ ] `specs/12-roadmap.md`: the milestone's status → Done (date, PRs); the plan in
      `docs/plans/` → Status Done.
- [ ] Every statement checked against the code (settings, shortcuts, commands), not memory.
