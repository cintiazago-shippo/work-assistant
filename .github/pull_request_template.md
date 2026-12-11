## What
<!-- One or two sentences. -->

## Slice / requirements
- Plan: `docs/plans/<file>.md` — slice `S?.?`
- Requirement IDs covered: <!-- e.g. TOD-FR-01, TOD-FR-03 -->

## How it was verified
- [ ] `make check` passes locally
- [ ] Tests added first for domain / use cases (names reference requirement IDs)
- [ ] Integration tests run against Postgres (if persistence changed)

## Decisions not in the spec
<!-- Each decision and the spec section where it is now recorded (e.g. "→ 04 §6"), or "none". -->

## Checklist (Definition of Done — specs/10-ai-driven-development.md §4)
- [ ] Every decision the spec didn't cover is written in the specs (section named above)
- [ ] Spec updated if behavior changed (status / changelog)
- [ ] ADR added if an architectural decision was made
- [ ] API client regenerated (`make gen-api`), no drift
- [ ] UI: keyboard accessible, loading / empty / error states
- [ ] No secrets, no edits to merged migrations
