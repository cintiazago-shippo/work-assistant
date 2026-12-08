# 05 — API Conventions

Status: Draft

The backend API is internal (renderer ↔ sidecar) but treated as a real contract:
OpenAPI is generated from FastAPI and the TypeScript client is generated from it
(`make gen-api`). CI fails if the committed client is out of date.

## Transport
- Base URL `http://127.0.0.1:<port>/api/v1`, header `Authorization: Bearer <session token>`.
- JSON, `snake_case` fields on the wire; the TS client maps to camelCase types.
- Timestamps ISO-8601 UTC; dates (`YYYY-MM-DD`) are in the user's TZ.

## Resources (per module)
```
/api/v1/todos                 GET, POST
/api/v1/todos/{id}            GET, PATCH, DELETE
/api/v1/todos/{id}:complete   POST          # custom actions use ":verb"
/api/v1/tasks/...  /incidents/...  /reviews/...  /study/...  /performance/...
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
Domain errors map to 409/422, not-found to 404, validation to 422.

## Concurrency
Aggregates carry `version`; `PATCH` requires `If-Match: <version>` → 412 on conflict.

## SSE event envelope
```json
{"id": "01J...", "type": "Agents.AgentRunProgressed", "occurred_at": "...",
 "item": {"module": "tasks", "type": "task", "id": "..."}, "data": {...}}
```
Clients reconnect with `Last-Event-ID`; server replays from the outbox.
