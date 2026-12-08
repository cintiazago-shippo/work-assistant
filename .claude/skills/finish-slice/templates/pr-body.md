## What
<one or two sentences>

## Slice / requirements
- Plan: `docs/plans/<plan-file>.md` — slice `S<m>.<n>`
- Requirement IDs covered: <IDs or "none (tooling)">
- Stacked on: <#PR or "main">

## How it was verified
- [ ] `make check` passes locally (<N> tests)
- [ ] Tests added first for domain / use cases (names reference requirement IDs)
- [ ] Integration tests run against Postgres (if persistence changed)

## Decisions not in the spec
<list, or "none">

## Checklist (Definition of Done — specs/10-ai-driven-development.md §4)
- [ ] Spec updated if behavior changed
- [ ] ADR added if an architectural decision was made
- [ ] API client regenerated (`make gen-api`), no drift
- [ ] UI: keyboard accessible, loading / empty / error states
- [ ] No secrets, no edits to merged migrations
