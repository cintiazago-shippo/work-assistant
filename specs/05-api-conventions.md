# 05 — API Conventions

Status: Draft

The backend API is internal (renderer ↔ sidecar) but treated as a real contract:
OpenAPI is generated from FastAPI (`work-assistant-openapi`) and TypeScript types from it
(`openapi-typescript` → `desktop/src/shared/api/schema.d.ts`), used by an `openapi-fetch`
client: `await unwrap(api().GET('/api/v1/todos'))`. Run `make gen-api` after any API change
and commit both files; CI's `api-drift` job fails if they are out of date. Every route has
an `operation_id` and documents errors as `Problem`.

**Query keys.** Frontend queries of a module start with the module id
(`['todos', 'list', filters]`): each streamed event refetches `[event.module]` — refresh is
per module, not per aggregate (finer refresh can come later). A screen that shows another
module's data uses that module's id in its key (e.g. Settings → Integrations uses
`['integrations', …]`). The SSE envelope type is hand-written in
`src/shared/events/types.ts` (the stream isn't in OpenAPI); backend tests cover its fields.

## Transport
- Base URL `http://127.0.0.1:<port>/api/v1`, header `Authorization: Bearer <session token>`.
- JSON, `snake_case` fields on the wire; the TS client maps to camelCase types.
- Timestamps ISO-8601 UTC; dates (`YYYY-MM-DD`) are in the user's TZ.

## Resources (per module)
```
/api/v1/todos                 GET, POST
/api/v1/todos/{id}            GET, PATCH, DELETE
/api/v1/todos/{id}:complete   POST          # custom actions use ":verb"
/api/v1/tasks/...  /incidents/...  /reviews/...  /study/...  /performance/...  /impact/...
/api/v1/agents/runs/{id}      GET
/api/v1/agents/runs/{id}:cancel | :message | /approvals/{aid}:resolve
/api/v1/dashboard             GET           # aggregated widgets payload
/api/v1/search?q=             GET           # global search (command palette)
/api/v1/events/stream         GET (SSE)     # app-wide event stream
/api/v1/agents/runs/{id}/stream GET (SSE)   # fine-grained run events
```

## Lists
Cursor pagination: `?limit=50&cursor=...` → `{items: [...], next_cursor: string|null}`.
Filtering with explicit query params (`status=open&due=today`), sorting `?sort=-created_at`.

## Errors
RFC 9457 `application/problem+json`:
```json
{"type": "https://work-assistant/errors/task-has-running-agents",
 "title": "Task has running agent runs", "status": 409,
 "detail": "Cancel or wait for 2 running agent runs", "code": "TASK_HAS_RUNNING_RUNS"}
```
Domain errors map to 409/422, not-found to 404, validation to 422. A malformed id in a path
is a 404 (ids are parsed with `EntityId.parse`), never a 500.

## Concurrency
Aggregates carry `version`; `PATCH` requires `If-Match: <version>` → 412 on conflict.

## SSE event stream
`GET /api/v1/events/stream` streams every committed domain event from the outbox
(`?token=` is accepted here because `EventSource` cannot set headers).

- Domain events are unnamed messages (`onmessage`); `id:` is the outbox position.
```
id: 42
data: {"id":"42","type":"Todos.TodoCompleted","occurred_at":"2026-12-08T15:00:00Z",
       "module":"todos","aggregate_id":"01J...","data":{...event fields...}}
```
- `module` is derived from the event type's context (`StudyNotes.X` -> `study_notes`).
  Clients refetch the affected queries for that module/aggregate.
- Reconnects send `Last-Event-ID` (automatic in browsers); a first connection may pass
  `?last_event_id=`. The server replays everything after it.
- `event: reset` means the client missed events that were already pruned (delivered events
  are kept 7 days): reload all data. `: ping` comments keep idle connections alive.
- Events are sent in position order and never skipped, even when transactions commit out
  of order (a row is sent once every older transaction has finished).
