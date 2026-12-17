# 01 — Architecture

Status: Draft

## 1. Architectural style

**Modular monolith with Clean Architecture inside each module**, delivered as a desktop
app made of three processes:

```
┌──────────────────────────── Electron app ─────────────────────────────┐
│                                                                        │
│  Renderer (React + TS)            Main process (Node/TS)               │
│  ─ UI, feature modules            ─ window, tray, notifications,       │
│  ─ talks HTTP/SSE to backend        global shortcuts, auto-update      │
│    through a typed client         ─ spawns & supervises the backend    │
│        ▲  preload (contextBridge: backend URL + session token, OS APIs)│
└────────┼───────────────────────────────────────────────────────────────┘
         │ HTTP + SSE/WebSocket on 127.0.0.1:<random port>, bearer token
┌────────▼───────────────────────────────────────────────────────────────┐
│  Backend sidecar (Python 3.13, FastAPI)                                 │
│  ─ modules: dashboard, incidents, tasks, reviews, study, performance,   │
│    todos  (+ future ones)                                               │
│  ─ shared kernel, agent runtime, MCP client hub, job workers            │
│  ─ exposes its own MCP server (so Claude Code etc. can use the app)     │
└────────┬───────────────────────────────────────────────────────────────┘
         │ SQLAlchemy (async, psycopg 3)
┌────────▼───────────┐     ┌─────────────────────────┐   ┌──────────────┐
│ PostgreSQL 16      │     │ External MCP servers    │   │ LLM provider │
│ (+ pgvector)       │     │ GitHub, Atlassian,      │   │ (Anthropic)  │
│ one schema/module  │     │ Slack, New Relic,       │   └──────────────┘
└────────────────────┘     │ incident.io, filesystem │
                           └─────────────────────────┘
```

Why a sidecar instead of doing everything in Node: Python is the best ecosystem for
agents (Claude Agent SDK, MCP SDK), data processing and summarization; the Electron
main process stays thin. See [ADR-0001](adr/0001-desktop-electron-python-sidecar.md).

## 2. Clean Architecture (backend)

Each module follows the same four layers. **Dependencies point inward only.**

```
interface (adapters in)   →  application  →  domain
infrastructure (adapters out) ──implements──▶ application ports
```

| Layer | Contains | May import |
|-------|----------|-----------|
| `domain` | Entities, value objects, aggregates, domain events, domain services, domain errors. Pure Python, no I/O, no frameworks. | `shared_kernel.domain` only |
| `application` | Use cases (commands/queries), DTOs, **ports** (abstract interfaces: repositories, gateways, agent runner, clock, unit of work), application events handlers. | `domain`, `shared_kernel` |
| `infrastructure` | Port implementations: SQLAlchemy repositories, MCP gateways, agent runner adapters, LLM clients, file system, git. | everything above + libraries |
| `interface` | FastAPI routers, request/response schemas, SSE streams, MCP tool definitions exposed by the app, CLI commands. | `application` (never `infrastructure` directly) |

Rules (enforced by `import-linter` in CI — see 11-testing):
1. `domain` never imports FastAPI, SQLAlchemy, Pydantic settings, httpx, or MCP libs.
2. Modules never import each other's internals. Cross-module communication is via
   (a) **domain/integration events** on the in-process event bus, or
   (b) a module's **public facade** (`<module>/api.py`) exposing query functions/DTOs.
3. No module reads another module's tables. Each module owns a Postgres schema.
4. The **composition root** (`app/bootstrap.py`) is the only place that wires
   infrastructure to ports (dependency injection).

### Use case shape

```python
# application/use_cases/start_agent_run.py
@dataclass(frozen=True)
class StartAgentRun:            # command
    task_id: TaskId
    profile: AgentProfileId
    instructions: str

class StartAgentRunHandler:
    def __init__(self, tasks: TaskRepository, runner: AgentRunnerPort,
                 uow: UnitOfWork, clock: Clock) -> None: ...
    async def __call__(self, cmd: StartAgentRun) -> AgentRunId: ...
```

Commands mutate state and return ids; queries return read DTOs and may use optimized
read models (CQRS-lite, same database).

## 3. Backend package layout

```
backend/
  pyproject.toml            # uv-managed
  src/work_assistant/
    app/
      bootstrap.py          # composition root, module registry
      settings.py           # pydantic-settings
      main.py               # FastAPI app factory, lifespan, uvicorn entry
    shared_kernel/
      domain/               # Entity, AggregateRoot, ValueObject, DomainEvent, ids, Result
      application/          # UnitOfWork, EventBus, Clock ports, pagination
      infrastructure/       # db session, outbox, event bus impl, logging, job queue
    platform/               # cross-cutting *capabilities* used by modules
      agents/               # agent runtime (see 04), AgentRun aggregate, profiles
      integrations/         # MCP client connections + typed gateways: GitHub, Jira...
      activity/             # activity log fed by events (used by performance/dashboard)
      mcp_server/           # the app's own MCP server
    modules/
      todos/       {domain,application,infrastructure,interface,module.py,api.py}
                   # infrastructure/migrations/: this module's Alembic history (own schema)
      tasks/       ...
      incidents/   ...
      reviews/     ...
      study/       ...
      performance/ ...
      dashboard/   ...
  tests/{unit,integration,contract,architecture}
```

## 4. Extension points — adding a new section

A module is registered by implementing one `ModuleDefinition` (backend) and one
`FeatureModule` (frontend). **Adding a feature must not require editing other modules.**

### Backend contract

Implemented in `shared_kernel/module.py` as the `Module` base class. Every extension point
has a default, so new ones can be added without breaking existing modules.

```python
class Module[C: DeclarativeContainer](ABC):
    name: ClassVar[str]                          # "study" (= folder name)
    schema: ClassVar[str | None] = None          # "study" (= name) if it has tables
    self_authenticated_paths: ClassVar[tuple[str, ...]] = ()  # check their own key, not the
                                                 # session token (MCP proxy, M2-D15); rare
    def create_container(self, core: CoreContainer) -> C: ...   # required
    def metadata(self) -> MetaData | None: ...                  # its tables
    def migrations(self) -> MigrationSource | None: ...         # <module>/infrastructure/migrations/
    def routers(self, container: C) -> Sequence[APIRouter]: ...  # mounted at /api/v1/<name>
    def event_types(self) -> Sequence[type[DomainEvent]]: ...
    def event_handlers(self, container: C) -> Sequence[EventSubscription]: ...
    def jobs(self, container: C) -> Sequence[JobDefinition]: ...  # "<name>.<job>", optional cron
    def facades(self, container: C) -> Mapping[FacadeKey[Any], object]: ...  # public queries
    async def on_startup(self, container: C) -> None: ...   # after migrations; e.g. resume work
    async def on_shutdown(self, container: C) -> None: ...  # before the DB closes
    # Added by later slices: agent_profiles, mcp_tools, search_providers.
```

A module's folder contains `domain/ application/ infrastructure/ interface/`, plus
`container.py` (its dependency-injector container, built on the core container),
`module.py` (defines `MODULE`) and `api.py` (public facade for other modules).
`tests/support/modules/bookmarks/` is the complete reference example (under `tests/`, so it
never ships). Routers are built by factories that receive their use-case handlers
(`build_router(save=..., get=...)`) from `module.py` — no dependency-injector wiring — and
the app mounts them at `/api/v1/<module name>`, so modules can't collide.

The registry discovers every package in `work_assistant/modules/` (feature modules) and
`work_assistant/platform/` (platform contexts such as `activity`); both use this contract and
their names are unique across both. Platform contexts are always on; `enabled_modules`
(None = all) limits which feature modules are wired. Every installed module is still
migrated, so a disabled module's schema stays consistent.

**Facades at runtime.** A module's `api.py` declares a protocol and a typed key, e.g.
`ACTIVITY_QUERIES = FacadeKey[ActivityQueries]("activity.queries")`; the module offers the
implementation in `facades()` and bootstrap registers it in `core.facades()`. Consumers call
`core.facades().get(ACTIVITY_QUERIES)` when they run. Typed keys rather than protocol classes,
because mypy rejects protocols as `type[T]`. Feature modules may import a platform context
only through its `api.py`, and platform contexts may use each other only through `api.py`
too (import-linter contracts). A consumer wraps a facade in a port of its own (e.g.
performance's `TodoCompletions` over `ACTIVITY_QUERIES`, agents' `McpServerResolver` over
`MCP_SERVERS`) so its application layer doesn't depend on the other context.

**Activity.** An event becomes part of the activity log by extending `ActivityEvent`
(shared kernel) and returning an `ActivityRecord` (`kind` like `todos.todo_completed`,
`item: WorkItemRef`, `summary`, flat `metadata`) from `activity()`. The `activity` context
subscribes to that base class, records each source event once and emits
`Activity.ActivityRecorded`.

### Frontend contract

```ts
export interface FeatureModule {
  id: string;                       // "study"
  nav: { label: string; icon: IconName; order: number; shortcut?: string };
  routes: RouteObject[];            // react-router routes, lazy-loaded
  widgets?: WidgetDefinition[];     // dashboard widgets (F1)
  commands?: CommandDefinition[];   // command palette entries
  settingsSections?: Component[];   // sections on the Settings page (S4.5: Performance)
}
```

A module can also contribute small **windows** (`windows: {name: Component}`), opened by the
main process at `#/window/<module>/<name>` without the shell (e.g. `todos/quick-add`).

Frontend modules are discovered from `src/modules/*/index.tsx` (each exports
`featureModule`); planned sections without a module yet come from `src/app/sections.json`
and show a placeholder page.

**Generator.** `make new-module name=<plural>` creates both halves (all layers, migration,
tests, page) from `tools/new_module/templates/` and passes `make check` as generated; CI's
`module-generator` job keeps the templates valid. Workflow: `.claude/skills/new-module`.

## 5. Frontend architecture (Electron renderer)

Feature-sliced structure, mirroring backend modules:

```
desktop/
  electron/            # main process + preload (TypeScript)
  src/
    app/               # providers, router, module registry, layout shell
    shared/
      api/             # generated OpenAPI client + TanStack Query hooks factory
      ui/              # design system (shadcn/ui based), icons
      lib/             # utils, date, keyboard shortcuts, sse client
    modules/
      dashboard/ todos/ tasks/ incidents/ reviews/ study/ performance/
        api/ components/ pages/ hooks/ model/ index.ts (FeatureModule)
```

- Server state: **TanStack Query** (cache, invalidation driven by SSE events).
- Client/UI state: **Zustand** (small per-module stores).
- Real-time: a single SSE connection `/events/stream` delivers app events
  (agent progress, entity changes); a client-side dispatcher invalidates queries.
- Renderer is sandboxed: `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`;
  only the preload bridge (`window.workAssistant`, typed in `electron/shared/bridge.ts`)
  exposes a minimal API: startup status + retry, `openExternal` (https only). Later slices
  add `showNotification`, `selectFolder`, `openInEditor`.
- The packaged renderer is served from `app://work-assistant` (custom protocol) with a strict
  CSP; routing uses a hash router so it works the same from the dev server.
- Feature modules (`src/modules/<id>/`) export a `FeatureModule` registered in
  `src/app/modules.ts`; eslint-plugin-boundaries enforces that they import only
  `src/shared` and themselves.

## 6. Process lifecycle

1. Electron main starts → ensures Postgres is reachable (`WA_DATABASE_URL`, or the managed
   Docker container on `127.0.0.1:54329` with a keychain-protected password; see 06) → picks a free port →
   generates a random session token → spawns backend `work-assistant-server` with
   `WA_PORT=N` and `WA_SESSION_TOKEN=T` in its environment (not on the command line, which
   other processes can read) → waits on `/api/v1/health`.
2. Renderer receives `{url, token}` via preload and builds the API client.
3. On quit: main sends `POST /admin/shutdown`, waits for graceful stop
   (agent runs are checkpointed, see 04), then kills process if needed.
4. Backend crash → main restarts it (max 3 times/5 min) and shows a banner.
5. Main-process jobs that must outlive the window read the backend with the session token:
   the menu-bar todo counter, and the **reminder to close the day** (S4.5): it reads
   `GET /performance/reminder` after startup, every 15 min, on wake from sleep and when the
   renderer reports a `performance` change, sets one timer for `next_at`, reads again when it
   fires, records `:shown`, then shows a native notification. Its click opens a page through
   the `window:open-route` IPC, limited to `OPEN_ROUTES` (checked in preload and renderer,
   SEC-NFR-03).

## 7. Cross-cutting concerns

| Concern | Approach |
|---------|----------|
| Events | Domain events collected on aggregates → dispatched after commit via **transactional outbox** → in-process bus → handlers & SSE. |
| Background work | Postgres-backed job queue (`procrastinate`, tables in `core`) — agent runs, syncs, daily review generation, schedulers. No Redis needed. Use cases enqueue through the `JobQueue` port; modules declare jobs (`JobDefinition`, optional cron in the user's timezone); the worker runs inside the backend process (`WA_JOBS_CONCURRENCY`, default 2). |
| Config | `pydantic-settings` + `~/.work-assistant/config.toml`; secrets in OS keychain. |
| Logging | `structlog` JSON logs to `~/.work-assistant/logs`, correlation id per request/agent run. |
| Observability | OpenTelemetry traces optional (off by default), local metrics page in Settings. |
| Errors | Domain errors → mapped to RFC 9457 problem+json (see 05). |
| Time | `Clock` port; all timestamps UTC in DB, user's timezone in UI. Day boundaries use user's TZ. |

## 8. Quality attributes

| Attribute | Target |
|-----------|--------|
| Startup | Window visible < 2 s; dashboard data < 1 s after backend ready |
| UI responsiveness | Interactions < 100 ms; lists virtualized |
| Resilience | Agent runs survive app restart (resumable or marked `interrupted`) |
| Extensibility | New module touches 0 existing module folders (verified by architecture test) |
| Portability | macOS Intel + Apple Silicon first; Linux & Windows later |
