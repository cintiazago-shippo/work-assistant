---
name: new-module
description: Add a new Work Assistant section/module (backend bounded context + desktop page) with the generator, then shape it to its feature spec. Use when starting a feature spec section (todos, tasks, incidents, reviews, study, performance, dashboard...) or any new module, or when the user says "create the X module".
---

# Add a module

A module = one bounded context: `backend/src/work_assistant/modules/<name>/` (its own
Postgres schema, routes at `/api/v1/<name>`) + `desktop/src/modules/<name>/` (its page).
Both are discovered automatically: no registry to edit. Rules: `specs/01-architecture.md`.

## 1. Decide the names (ask the user if the spec doesn't settle them)
- `name`: plural snake_case = schema = route = frontend id. E.g. `todos`, `study_notes`.
- `entity`: the main aggregate, singular snake_case (`todo`). The generator guesses it;
  pass `entity=` when the guess is wrong (`news` → `entity=news_item`).
- Navigation (`label`, `icon`, `order`, `shortcut`) comes from
  `desktop/src/app/sections.json` for planned sections; pass them for new ones
  (icon = a lucide-react name, e.g. `ListTodo`).

## 2. Plan, then generate
1. Read the feature spec (`specs/features/F*.md`) and `specs/03-domain-model.md`.
2. Write `docs/plans/<milestone>-<name>.md`: slices, requirement IDs per slice, schema,
   events, API. Wait for approval.
3. Generate on a new branch (`feat/s<m>.<n>-<name>-...`):
   ```bash
   make new-module name=todos            # + entity= label= icon= order= shortcut=
   make check                             # passes as generated: confirm before changing
   ```
   It creates every layer, a migration `0001`, unit + integration tests, the page, query
   hooks and a page test, then runs `make gen-api`.

## 3. Shape it to the spec (tests first, one vertical slice at a time)
| Layer | What to change |
|-------|----------------|
| `domain/` | Replace the example `title` rules with the spec's aggregate, value objects, invariants and events (`<Module>.<PastTense>`). Pure Python. |
| `application/` | Ports and use cases (commands/queries) per requirement. Test with the in-memory fakes in the generated unit test. |
| `infrastructure/tables.py` + migration | Change the table, then: before the module is merged, edit `0001` to match; after, `make migration schema=<name> m="..."` (never edit merged migrations). The drift test fails if they disagree. |
| `interface/router.py` | Routes with explicit `operation_id`s; errors come from domain errors. Then `make gen-api`. |
| `module.py` | Register new event types, handlers (`EventSubscription`), jobs (`JobDefinition("<name>.<job>", ...)`). |
| `api.py` | Only what other modules may use (read DTOs, queries). |
| desktop `api.ts` | Query keys **start with the module id** (`['todos', ...]`) so live events refresh them. |
| desktop page | Screens from the spec's UI section: keyboard accessible; loading, empty and error states. |

Test names reference requirement IDs (e.g. `test_tod_fr_01_quick_add_parses_priority`).

## 4. Finish
`make check` (backend, desktop, architecture rules), then the `finish-slice` skill.
Update the spec if behavior differs, and the plan's slice table after merge.

## Pitfalls
- A module may import only `shared_kernel` (and other modules' `api.py`); import-linter fails otherwise.
- Never put SQLAlchemy/FastAPI/pydantic in `domain/`, or SQLAlchemy/FastAPI in `application/`.
- The generated `title` field and "Add" form are only an example: replace them.
- Reserved names: `core`, `public`, `settings`, `system`, `events`, `health`, `app`, `shared`.
  Platform context names (`activity`, ...) are taken too.
- Events the user would see in a day summary extend `ActivityEvent` (shared kernel) and
  describe themselves in `activity()` (kind `<module>.<what_happened>`): the activity log
  records them without importing the module.
- Reading another module's queries: use its facade key from `api.py`
  (`core.facades().get(KEY)`), never its internals.
- In a module container, read core settings with `core.config.provided["key"]`
  (`core.config.key` fails on the dependencies placeholder); helper functions in the class
  body cannot see other providers, so write each provider out.
- Fakes in unit tests must track loaded aggregates like the real repository does, or
  committed events go missing.
