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
      mcp_hub/              # MCP client connections registry
      integrations/         # typed gateways on top of MCP: GitHub, Jira, Slack...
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

```python
class ModuleDefinition(Protocol):
    name: str                                   # "study"
    db_schema: str                              # "study"
    def routers(self) -> list[APIRouter]: ...
    def register_dependencies(self, c: Container) -> None: ...
    def event_handlers(self) -> list[EventSubscription]: ...
    def jobs(self) -> list[JobDefinition]: ...            # background/periodic jobs
    def agent_profiles(self) -> list[AgentProfile]: ...   # agents this module offers
    def mcp_tools(self) -> list[McpToolDefinition]: ...   # tools exposed by the app's MCP server
    def dashboard_widgets(self) -> list[WidgetProvider]: ...  # data providers for F1
    def search_providers(self) -> list[SearchProvider]: ...   # for command palette search
```

`bootstrap.py` loads modules from a list in settings (`enabled_modules`), so a module
can be disabled without code changes.

### Frontend contract

```ts
export interface FeatureModule {
  id: string;                       // "study"
  nav: { label: string; icon: IconName; order: number; shortcut?: string };
  routes: RouteObject[];            // react-router routes, lazy-loaded
  widgets?: WidgetDefinition[];     // dashboard widgets (F1)
  commands?: CommandDefinition[];   // command palette entries
  settingsPanel?: LazyComponent;    // module settings page
}
```

`src/app/modules.ts` is the registry (one import line per module).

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
- Renderer is sandboxed: `contextIsolation: true`, `nodeIntegration: false`; only the
  preload bridge exposes a minimal API (`getBackendInfo`, `openExternal`,
  `showNotification`, `selectFolder`, `openInEditor`).

## 6. Process lifecycle

1. Electron main starts → ensures Postgres is reachable (see 06) → picks a free port →
   generates a random session token → spawns backend `work-assistant-server` with
   `WA_PORT=N` and `WA_SESSION_TOKEN=T` in its environment (not on the command line, which
   other processes can read) → waits on `/api/v1/health`.
2. Renderer receives `{url, token}` via preload and builds the API client.
3. On quit: main sends `POST /admin/shutdown`, waits for graceful stop
   (agent runs are checkpointed, see 04), then kills process if needed.
4. Backend crash → main restarts it (max 3 times/5 min) and shows a banner.

## 7. Cross-cutting concerns

| Concern | Approach |
|---------|----------|
| Events | Domain events collected on aggregates → dispatched after commit via **transactional outbox** → in-process bus → handlers & SSE. |
| Background work | Postgres-backed job queue (`procrastinate`) — agent runs, syncs, daily review generation, schedulers. No Redis needed. |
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
