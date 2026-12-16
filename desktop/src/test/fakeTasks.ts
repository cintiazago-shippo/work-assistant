/** A fake Tasks backend (S3.1–S3.4 endpoints) for page tests. */
import type { Approval, Plan, StepRun, Task } from '@/modules/tasks/api'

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
    steps: [],
    step_queue: [],
    cost_usd: 0,
    retarget_steps: [],
    rebase_steps: [],
    done_suggested: false,
    prs_synced_at: null,
    prs_sync_error: null,
    cleanup_branches: [],
    cleaned_up_at: null,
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
    checked: [],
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
    /** Pending approvals of agent runs, by run id (S3.5). */
    approvals: new Map<string, Approval[]>(),
    /** Makes `pr:open` fail with this reason (S3.6). */
    prFails: null as string | null,
    /** What `prs:sync` changes on the task (S3.7). */
    synced: {} as Partial<Task>,
  }

  /** A step's run ends (what the agents' events would do, S3.5). */
  const finishStep = (taskId: string, n: number, status: StepRun['status'], text?: string) => {
    const task = state.tasks.find((t) => t.id === taskId)
    if (!task) throw new Error('no task')
    const step = task.steps.find((s) => s.n === n)
    if (!step) throw new Error('no step')
    const steps = task.steps.map((s) =>
      s.n === n
        ? {
            ...s,
            status,
            finished_at: new Date().toISOString(),
            summary: status === 'done' ? (text ?? s.summary) : s.summary,
            reason: status === 'done' ? null : (text ?? 'failed'),
            pr:
              status === 'done'
                ? {
                    status: 'proposed' as const,
                    title: `feat: ${s.branch}`,
                    body: '## What\nThe step.',
                    head: s.branch,
                    base: s.start_point ?? 'main',
                    diff_stat: ' a.py | 2 +-',
                    commits: [{ sha: 'abc1234def', subject: 'feat: the step' }],
                    number: null,
                    url: null,
                    error: null,
                    opened_at: null,
                    rewritten: false,
                  }
                : s.pr,
          }
        : s,
    )
    const active = task.active_run_ids.filter((r) => r !== step.run_id)
    const [next, ...rest] = status === 'done' ? task.step_queue : []
    save(task, {
      steps,
      active_run_ids: active,
      step_queue: status === 'done' ? task.step_queue : [],
    })
    if (next !== undefined) {
      const current = state.tasks.find((t) => t.id === taskId)
      if (current) startStep(current, next, rest)
    }
  }

  const startStep = (task: Task, n: number, queue: number[] = task.step_queue) => {
    const plan = task.plan
    const planStep = plan?.steps.find((s) => s.n === n)
    if (!plan || !planStep) return problem(404, 'NOT_FOUND', `no step ${n}`)
    if (!plan.approved_at) {
      return problem(409, 'PLAN_NOT_APPROVED', 'approve the plan before starting its steps')
    }
    const earlier = plan.steps.filter((s) => s.n < n && s.repo_path === planStep.repo_path).at(-1)
    const before = earlier && task.steps.find((s) => s.n === earlier.n)
    if (earlier && before?.status !== 'done') {
      return problem(
        409,
        'STEP_NOT_READY',
        `step ${earlier.n} isn't done yet: step ${n} starts from its branch`,
      )
    }
    const runId = `r${state.nextId++}`
    const existing = task.steps.find((s) => s.n === n)
    const key = task.jira?.key ?? 'task'
    const step: StepRun = existing
      ? {
          ...existing,
          status: 'running',
          run_ids: [...existing.run_ids, runId],
          run_id: runId,
          finished_at: null,
          reason: null,
        }
      : {
          n,
          branch: `wa/${key}-${n}-${planStep.title.toLowerCase().split(' ').slice(0, 3).join('-')}`,
          start_point: before?.branch ?? null,
          status: 'running',
          run_ids: [runId],
          run_id: runId,
          started_at: new Date().toISOString(),
          finished_at: null,
          cost_usd: 0.64,
          summary: null,
          reason: null,
        }
    return json(
      save(task, {
        steps: [...task.steps.filter((s) => s.n !== n), step].sort((a, b) => a.n - b.n),
        active_run_ids: [...task.active_run_ids, runId],
        step_queue: queue.filter((q) => q !== n),
        status:
          task.status === 'planning' || task.status === 'backlog' ? 'in_progress' : task.status,
      }),
    )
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
    const answer = /^\/api\/v1\/agents\/runs\/([^/]+)\/approvals\/([^/:]+):answer$/.exec(path)
    if (answer) {
      const [, runId = '', approvalId] = answer
      state.approvals.set(
        runId,
        (state.approvals.get(runId) ?? []).filter((a) => a.id !== approvalId),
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
        approvals: state.approvals.get(run[1] ?? '') ?? [],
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
    const stepPath = /^\/steps\/(\d+):(start|follow-up)$/.exec(rest ?? '')
    if (stepPath && stepPath[2] === 'start') return startStep(task, Number(stepPath[1]))
    if (stepPath && stepPath[2] === 'follow-up') {
      const n = Number(stepPath[1])
      const step = task.steps.find((s) => s.n === n)
      if (!step) return problem(409, 'STEP_NOT_STARTED', `step ${n} hasn't run yet`)
      if (step.status === 'running' || step.status === 'waiting') return json(task)
      return startStep(task, n)
    }
    if (rest === '/steps:start-all') {
      const remaining = (task.plan?.steps ?? [])
        .map((s) => s.n)
        .filter((n) => task.steps.find((s) => s.n === n)?.status !== 'done')
      const [first, ...queue] = remaining
      if (first === undefined) return problem(409, 'STEPS_DONE', 'every step is done')
      return startStep(task, first, queue)
    }
    const prPath = /^\/steps\/(\d+)\/pr:(open|dismiss|propose)$/.exec(rest ?? '')
    if (prPath) {
      const n = Number(prPath[1])
      const step = task.steps.find((s) => s.n === n)
      if (!step?.pr) return problem(409, 'PR_NOT_PROPOSED', `step ${n} has no PR waiting`)
      const pr = step.pr
      let next = pr
      if (prPath[2] === 'dismiss') next = { ...pr, status: 'dismissed' }
      if (prPath[2] === 'propose') next = { ...pr, status: 'proposed' }
      if (prPath[2] === 'open') {
        if (state.prFails) {
          next = { ...pr, status: 'failed', error: state.prFails }
        } else {
          const number = 40 + state.nextId++
          const url = `https://github.com/goshippo/rating/pull/${number}`
          next = {
            ...pr,
            status: 'open',
            number,
            url,
            title: String(body?.['title'] ?? pr.title),
            opened_at: new Date().toISOString(),
          }
          const steps = task.steps.map((s) => (s.n === n ? { ...s, pr: next } : s))
          const outcome = {
            id: `o${state.nextId++}`,
            kind: 'pull_request' as const,
            title: `#${number} ${next.title}`,
            url,
            content_md: null,
            source: 'agent' as const,
            run_id: step.run_id,
            step: n,
            created_at: new Date().toISOString(),
          }
          return json(
            save(task, {
              steps,
              outcomes: [...task.outcomes, outcome],
              status: task.status === 'in_progress' ? 'in_review' : task.status,
            }),
          )
        }
      }
      return json(
        save(task, { steps: task.steps.map((s) => (s.n === n ? { ...s, pr: next } : s)) }),
      )
    }
    if (rest === '/steps:stop-queue') return json(save(task, { step_queue: [] }))
    // S3.7: the server's answers are set by the test on `state`; these just record.
    if (rest === '/prs:sync') {
      return json(save(task, { prs_synced_at: new Date().toISOString(), ...state.synced }))
    }
    const retarget = /^\/steps\/(\d+)\/pr:retarget$/.exec(rest ?? '')
    if (retarget) {
      const n = Number(retarget[1])
      const steps = task.steps.map((s) =>
        s.n === n && s.pr ? { ...s, pr: { ...s.pr, base: 'main' } } : s,
      )
      return json(save(task, { steps, retarget_steps: [], rebase_steps: [n] }))
    }
    const rebase = /^\/steps\/(\d+):rebase$/.exec(rest ?? '')
    if (rebase) return startStep(task, Number(rebase[1]))
    if (rest === ':dismiss-done') return json(save(task, { done_suggested: false }))
    if (rest === ':cleanup') {
      return json(save(task, { cleaned_up_at: new Date().toISOString() }))
    }
    const criterion = /^\/plan\/criteria\/(\d+)$/.exec(rest ?? '')
    if (criterion && task.plan) {
      const index = Number(criterion[1])
      const others = (task.plan.checked ?? []).filter((i) => i !== index)
      const checked = body?.['checked'] ? [...others, index].sort() : others
      return json(save(task, { plan: { ...task.plan, checked } }))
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

  return { state, fetch, finishStep }
}
