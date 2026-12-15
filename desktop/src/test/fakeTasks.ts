/** A fake Tasks backend (S3.1–S3.4 endpoints) for page tests. */
import type { Plan, Task } from '@/modules/tasks/api'

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const problem = (status: number, code: string, detail: string) =>
  json({ type: 'about:blank', title: detail, detail, status, code }, status)

export const ROOT = '/Users/cintia/dev/projects'

export function makeTask(id: string, title: string, extra: Partial<Task> = {}): Task {
  return {
    id,
    title,
    status: 'backlog',
    description_md: '',
    notes_md: '',
    jira: null,
    outcomes: [],
    repos: [],
    active_run_ids: [],
    plan: null,
    planner_run_id: null,
    planning_error: null,
    context: [],
    created_at: '2026-12-14T15:00:00Z',
    updated_at: '2026-12-14T15:00:00Z',
    version: 1,
    ...extra,
  }
}

export function jira(key: string, extra: Partial<NonNullable<Task['jira']>> = {}): Task['jira'] {
  return {
    key,
    url: `https://shippo.atlassian.net/browse/${key}`,
    status: 'To Do',
    issue_type: 'Task',
    priority: 'Medium',
    project: key.split('-')[0] ?? null,
    parent_key: null,
    labels: [],
    components: ['manifests'],
    ...extra,
  }
}

export function makePlan(extra: Partial<Plan> = {}): Plan {
  return {
    version: 1,
    summary: 'Add the endpoint, then show it.',
    spec_md: '## Approach',
    acceptance_criteria: ['The tab shows manifests'],
    risks: ['Slow queries'],
    steps: [
      {
        n: 1,
        title: 'Add the manifests endpoint',
        description_md: 'In manifestService.',
        acceptance_criteria: ['GET /manifests works'],
        repo_path: `${ROOT}/manifestService`,
        files: ['src/manifests.py'],
      },
      {
        n: 2,
        title: 'Show it on the dashboard',
        description_md: '',
        acceptance_criteria: [],
        repo_path: `${ROOT}/rating`,
        files: [],
      },
    ],
    source: 'r1',
    created_at: '2026-12-15T12:00:00Z',
    approved_at: null,
    ...extra,
  }
}

const REPOS = [
  { name: 'manifestService', base: 'main', score: 40, reasons: ['Matches component manifests'] },
  { name: 'rating', base: 'develop', score: 0, reasons: [] },
  { name: 'api', base: 'master', score: 0, reasons: [] },
]

export interface Call {
  method: string
  path: string
  query: string
  body?: Record<string, unknown>
  ifMatch: string | null
}

/** State + a `fetch` that answers like the backend. */
export function fakeTasks(initial: Task[] = []) {
  const state = {
    tasks: [...initial],
    calls: [] as Call[],
    jiraConnected: true,
    /** Status changes the server refuses, by status. */
    refuse: new Map<string, string>(),
    nextId: 100,
    /** Context links that can't be read now (titles), for CONTEXT_UNREADABLE. */
    unreadable: new Set<string>(),
    repos: REPOS,
  }

  const save = (task: Task, change: Partial<Task>) => {
    const next = {
      ...task,
      ...change,
      version: task.version + 1,
      updated_at: new Date().toISOString(),
    }
    state.tasks = state.tasks.map((t) => (t.id === task.id ? next : t))
    return next
  }

  const fetch = async (request: Request) => {
    const url = new URL(request.url)
    const path = decodeURIComponent(url.pathname)
    const multipart = (request.headers.get('content-type') ?? '').startsWith('multipart/')
    const form = multipart ? await request.formData() : null
    const text = form ? '' : await request.text()
    const body = form
      ? { file: (form.get('file') as File | null)?.name }
      : text
        ? (JSON.parse(text) as Record<string, unknown>)
        : undefined
    const ifMatch = request.headers.get('if-match')
    state.calls.push({ method: request.method, path, query: url.search, body, ifMatch })
    const method = request.method

    if (path === '/api/v1/tasks' && method === 'GET') return json(state.tasks)
    if (path === '/api/v1/tasks' && method === 'POST') {
      const key = body?.['jira_key'] as string | undefined
      if (key) {
        if (!state.jiraConnected) {
          return problem(409, 'JIRA_NOT_CONNECTED', 'sign in to Atlassian in Settings')
        }
        if (key !== 'CET-88') return problem(404, 'NOT_FOUND', `Jira has no issue ${key}`)
        if (state.tasks.some((t) => t.jira?.key === key && t.status !== 'cancelled')) {
          return problem(409, 'TASK_EXISTS', `${key} already has a task`)
        }
      }
      const task = makeTask(
        String(state.nextId++),
        key ? 'Partner instrumentation for /manifests' : String(body?.['title']),
        {
          jira: key ? jira(key) : null,
          description_md: key
            ? 'AC:\n* Add the manifests tab'
            : String(body?.['description_md'] ?? ''),
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      )
      state.tasks = [task, ...state.tasks]
      return json(task, 201)
    }
    if (path === '/api/v1/tasks/repos') {
      return json({
        root: ROOT,
        root_exists: true,
        scanned_at: '2026-12-15T12:00:00Z',
        repos: state.repos.map((r) => ({
          path: `${ROOT}/${r.name}`,
          name: r.name,
          base_branch: r.base,
          remote: `goshippo/${r.name}`,
          score: url.searchParams.get('suggest_for') ? r.score : 0,
          reasons: url.searchParams.get('suggest_for') ? r.reasons : [],
          chosen: false,
        })),
      })
    }
    if (/^\/api\/v1\/agents\/runs\/[^/]+\/log$/.test(path)) {
      const line = (seq: number, kind: string, payload: object) => ({
        seq,
        kind,
        payload,
        at: '2026-12-15T12:00:00Z',
      })
      return json({
        items: [
          line(1, 'message', { text: 'Instructions: plan it' }),
          line(2, 'message', { text: 'Reading the manifests code.' }),
          line(3, 'tool_call', { tool: 'Bash', input: { command: 'git log -5' } }),
        ],
      })
    }
    const cancelled = /^\/api\/v1\/agents\/runs\/([^/:]+):cancel$/.exec(path)
    if (cancelled) {
      state.tasks = state.tasks.map((t) =>
        t.planner_run_id === cancelled[1]
          ? {
              ...t,
              planner_run_id: null,
              active_run_ids: [],
              planning_error: 'cancelled',
              version: t.version + 1,
            }
          : t,
      )
      return json({})
    }
    const run = /^\/api\/v1\/agents\/runs\/([^/]+)$/.exec(path)
    if (run) {
      return json({
        id: run[1],
        profile: 'implementer',
        title: 'Step 1 · cache keys',
        instructions: '',
        workspace: {},
        status: 'running',
        status_reason: null,
        approvals: [],
        cost_usd: 0.64,
        max_cost_usd: 5,
        turns: 3,
        summary: null,
        created_at: '2026-12-15T12:00:00Z',
        started_at: '2026-12-15T12:00:00Z',
        finished_at: null,
        version: 1,
        mcp_servers: [],
      })
    }

    const [, id, rest] = /^\/api\/v1\/tasks\/([^/:]+)(.*)$/.exec(path) ?? []
    const task = state.tasks.find((t) => t.id === id)
    if (!task) return problem(404, 'NOT_FOUND', 'no such task')
    if (ifMatch && Number(ifMatch) !== task.version) {
      return problem(412, 'PRECONDITION_FAILED', 'stale version')
    }
    if (rest === '' && method === 'GET') return json(task)
    if (rest === '' && method === 'PATCH') return json(save(task, body as Partial<Task>))
    if (rest === ':status') {
      const status = body?.['status'] as Task['status']
      const refused = state.refuse.get(status)
      if (refused) return problem(409, 'TASK_RUN_ACTIVE', refused)
      return json(save(task, { status }))
    }
    if (rest === '/repos') {
      const repos = (body?.['repos'] as { path: string; base_branch: string | null }[]).map((r) => {
        const found = state.repos.find((x) => `${ROOT}/${x.name}` === r.path)
        return {
          path: r.path,
          name: found?.name ?? r.path,
          base_branch: r.base_branch ?? found?.base ?? 'main',
        }
      })
      return json(save(task, { repos }))
    }
    if (rest === '/outcomes' && method === 'POST') {
      const outcome = {
        id: `o${state.nextId++}`,
        kind: body?.['kind'] as Task['outcomes'][number]['kind'],
        title: (body?.['title'] as string) || (body?.['url'] as string) || 'Note',
        url: (body?.['url'] as string | null) ?? null,
        content_md: (body?.['content_md'] as string | null) ?? null,
        source: 'me' as const,
        run_id: null,
        created_at: new Date().toISOString(),
      }
      return json(save(task, { outcomes: [...task.outcomes, outcome] }), 201)
    }
    if (rest === '/context/links' && method === 'POST') {
      const link = String(body?.['url'])
      if (link.includes('login')) {
        return problem(
          422,
          'INVALID_VALUE',
          'web: the page has almost no text (40 characters); it may need a login or JavaScript',
        )
      }
      const kind = link.includes('/wiki/')
        ? 'confluence'
        : link.includes('github.com')
          ? 'github'
          : 'web'
      const title =
        kind === 'confluence'
          ? 'Manifests API — design'
          : kind === 'github'
            ? 'goshippo/manifestService #412 — Paginate'
            : 'Carrier guide'
      const doc = {
        id: `c${state.nextId++}`,
        kind: kind as 'web',
        title,
        url: link,
        file: null,
        added_at: new Date().toISOString(),
        last_read: { at: new Date().toISOString(), chars: 12400 },
      }
      return json(save(task, { context: [...(task.context ?? []), doc] }), 201)
    }
    if (rest === '/context/files' && method === 'POST') {
      const name = String(body?.['file'])
      if (name.endsWith('.exe'))
        return problem(
          422,
          'INVALID_VALUE',
          `${name}: only text, markdown, code, PDF and image files`,
        )
      const type = name.endsWith('.pdf') ? 'pdf' : name.endsWith('.png') ? 'image' : 'text'
      const doc = {
        id: `c${state.nextId++}`,
        kind: 'file' as const,
        title: name,
        url: null,
        file: { name, size: 2_400_000, media_type: '', type: type as 'pdf' },
        added_at: new Date().toISOString(),
        last_read: type === 'text' ? { at: new Date().toISOString(), chars: 7 } : null,
      }
      return json(save(task, { context: [...(task.context ?? []), doc] }), 201)
    }
    const ctx = /^\/context\/([^/:]+)(.*)$/.exec(rest ?? '')
    if (ctx) {
      const doc = (task.context ?? []).find((d) => d.id === ctx[1])
      if (!doc) return problem(404, 'NOT_FOUND', 'no such document')
      if (method === 'DELETE') {
        return json(save(task, { context: (task.context ?? []).filter((d) => d.id !== doc.id) }))
      }
      if (ctx[2] === ':read') return json(save(task, {}))
      if (ctx[2] === '/preview') {
        const isFile = doc.file && doc.file.type !== 'text'
        return json({
          doc,
          text: isFile ? null : `# ${doc.title}\n\nSource: ${doc.url}\n\n---\n\n# Goals\n\nPaging.`,
          truncated: false,
          pages: doc.file?.type === 'pdf' ? 18 : null,
        })
      }
    }
    if (rest === ':plan') {
      const chosen =
        (body?.['context_ids'] as string[] | undefined) ?? (task.context ?? []).map((d) => d.id)
      const bad = (task.context ?? []).filter(
        (d) => chosen.includes(d.id) && state.unreadable.has(d.title),
      )
      if (bad.length) {
        return problem(
          409,
          'CONTEXT_UNREADABLE',
          "these context documents can't be read now — untick them or try again: " +
            bad.map((d) => `${d.title}: GitHub: not found (or you can't see it)`).join('; '),
        )
      }
      if (task.repos.length === 0)
        return problem(409, 'TASK_NO_REPOS', 'pick the repositories first')
      const runId = `r${state.nextId++}`
      return json(
        save(task, {
          planner_run_id: runId,
          active_run_ids: [runId],
          planning_error: null,
          status: task.status === 'backlog' ? 'planning' : task.status,
        }),
      )
    }
    if (rest === '/plan' && method === 'PUT') {
      const edit = body as {
        summary: string
        spec_md: string
        acceptance_criteria: string[]
        risks: string[]
        steps: {
          title: string
          description_md: string
          acceptance_criteria: string[]
          repo_path: string
          files: string[]
        }[]
      }
      const plan = makePlan({
        ...edit,
        steps: edit.steps.map((st, i) => ({ n: i + 1, ...st })),
        version: (task.plan?.version ?? 0) + 1,
        source: 'me',
        approved_at: null,
      })
      return json(save(task, { plan }))
    }
    if (rest === '/plan:approve' && task.plan) {
      return json(save(task, { plan: { ...task.plan, approved_at: new Date().toISOString() } }))
    }
    const removed = /^\/outcomes\/(.+)$/.exec(rest ?? '')
    if (removed && method === 'DELETE') {
      return json(save(task, { outcomes: task.outcomes.filter((o) => o.id !== removed[1]) }))
    }
    return problem(404, 'NOT_FOUND', `unexpected ${method} ${path}`)
  }

  return { state, fetch }
}
