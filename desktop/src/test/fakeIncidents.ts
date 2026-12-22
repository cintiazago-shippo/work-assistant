/** A small in-memory stand-in for the incidents API (S6.1, S6.2 page tests). */
import type {
  Hypothesis,
  Investigation,
  InvestigatorRun,
  Repos,
  Signal,
  Source,
  SourcePreview,
  TimelineEntry,
  WaitingInvestigation,
} from '@/modules/incidents/api'

import { json } from './fakeReviews'

const problem = (status: number, detail: string, code: string) =>
  json({ type: 'about:blank', title: detail, status, detail, code }, status)

const PENDING = { state: 'pending', reason: null, collected_at: null } as const

export function signal(n: number, over: Partial<Signal> = {}): Signal {
  return {
    id: `s${n}`,
    kind: 'note',
    title: `Signal ${n}`,
    body_md: '',
    url: null,
    at: null,
    source: null,
    added_by: 'me',
    data: {},
    created_at: '2026-12-21T13:52:00Z',
    ...over,
  }
}

export function hypothesis(n: number, over: Partial<Hypothesis> = {}): Hypothesis {
  return {
    id: `h${n}`,
    statement: `Hypothesis ${n}`,
    confidence: 0.5,
    evidence: [],
    next_check: '',
    status: 'open',
    added_by: 'agent',
    run: 1,
    updated_by_run: null,
    edited: false,
    root_cause: false,
    created_at: '2026-12-22T14:00:00Z',
    version: 1,
    ...over,
  }
}

export function timelineEntry(n: number, over: Partial<TimelineEntry> = {}): TimelineEntry {
  return {
    id: `t${n}`,
    at: '2026-12-22T14:00:00Z',
    what: `Entry ${n}`,
    kind: 'source',
    url: null,
    signal_id: null,
    source: null,
    run: null,
    ...over,
  }
}

export function investigatorRun(n: number, over: Partial<InvestigatorRun> = {}): InvestigatorRun {
  return {
    id: `r${n}`,
    number: n,
    agent_run_id: `run_${n}`,
    status: 'running',
    summary: '',
    reason: null,
    repo: null,
    commit: null,
    repo_note: null,
    cost_usd: null,
    counts: {},
    started_at: '2026-12-22T14:00:00Z',
    finished_at: null,
    profile: 'investigator',
    hypothesis_id: null,
    branch: null,
    repro: null,
    ...over,
  }
}

export function parseLink(link: string): { source: Source; kind: 'incident' | 'bug' } | null {
  const io = /app\.incident\.io\/[^/]+\/incidents\/(\w+)/.exec(link)
  if (io?.[1]) {
    return {
      source: {
        system: 'incidentio',
        key: io[1],
        url: link,
        label: `incident.io ${io[1]}`,
        detail: '',
        ...PENDING,
      },
      kind: 'incident',
    }
  }
  const jira = /^([A-Z][A-Z0-9]+-\d+)$/.exec(link)
  if (jira?.[1]) {
    return {
      source: { system: 'jira', key: jira[1], url: '', label: jira[1], detail: '', ...PENDING },
      kind: 'bug',
    }
  }
  return null
}

/** What the status menu offers (the server's ``allowed_moves``). */
export function movesFrom(status: Investigation['status']): Investigation['status'][] {
  if (status === 'closed') return ['investigating']
  if (status === 'resolved') return ['investigating', 'closed']
  return (['open', 'investigating', 'mitigated', 'resolved'] as const).filter((s) => s !== status)
}

export function investigation(n: number, over: Partial<Investigation> = {}): Investigation {
  return {
    id: `i${n}`,
    number: n,
    kind: 'bug',
    title: `Investigation ${n}`,
    severity: 'SEV3',
    status: 'open',
    sources: [],
    notes_md: '',
    root_cause_md: null,
    root_cause_unknown: false,
    root_cause: null,
    root_cause_hypothesis_id: null,
    fix_task_id: null,
    fix_task_title: null,
    fix_task_done: false,
    allowed_moves: movesFrom(over.status ?? 'open'),
    opened_at: '2026-12-21T13:51:00Z',
    updated_at: '2026-12-21T13:51:00Z',
    resolved_at: null,
    closed_at: null,
    version: 1,
    ...over,
  }
}

export interface Call {
  method: string
  path: string
  body: unknown
  query: string
}

export function fakeIncidents(initial: Investigation[] = []) {
  const state = {
    items: [...initial],
    calls: [] as Call[],
    signals: {} as Record<string, Signal[]>,
    /** What the preview answers, by link. */
    previews: {} as Record<string, Partial<SourcePreview>>,
    hypotheses: {} as Record<string, Hypothesis[]>,
    timeline: {} as Record<string, TimelineEntry[]>,
    runs: {} as Record<string, InvestigatorRun[]>,
    repos: { clones: [], suggested: null, commit: null } as Repos,
    waiting: [] as WaitingInvestigation[],
  }
  const fetch = async (request: Request): Promise<Response | null> => {
    const url = new URL(request.url)
    const path = url.pathname
    if (!path.startsWith('/api/v1/incidents')) return null
    const text = ['POST', 'PATCH'].includes(request.method) ? await request.text() : ''
    const body = text ? (JSON.parse(text) as Record<string, unknown>) : null
    state.calls.push({ method: request.method, path, body, query: url.search })

    if (path === '/api/v1/incidents/sources:parse') {
      const parsed = parseLink(String(body?.link ?? ''))
      return parsed
        ? json(parsed)
        : problem(422, 'Not a Jira key or a New Relic, incident.io or Slack link', 'INVALID_VALUE')
    }
    if (path === '/api/v1/incidents/sources:preview') {
      const link = String(body?.link ?? '')
      const parsed = parseLink(link)
      if (!parsed) return problem(422, 'Not a link', 'INVALID_VALUE')
      return json({ ...parsed, title: null, severity: null, reason: null, ...state.previews[link] })
    }
    if (path === '/api/v1/incidents/waiting') return json({ items: state.waiting })
    const act = /^\/api\/v1\/incidents\/([^/:]+)(:resolve|\/fix-task)$/.exec(path)
    if (act) {
      const owner = state.items.find((x) => x.id === act[1])
      if (!owner) return problem(404, 'not found', 'NOT_FOUND')
      if (act[2] === ':resolve') {
        if (Number(request.headers.get('if-match')) !== owner.version) {
          return problem(412, 'changed meanwhile', 'CONCURRENCY_CONFLICT')
        }
        const unknown = Boolean(body?.unknown)
        owner.root_cause_unknown = unknown
        owner.root_cause_md = unknown ? null : String(body?.root_cause_md ?? '')
        owner.root_cause = unknown ? 'Unknown' : owner.root_cause_md
        owner.status = 'resolved'
      } else if (!owner.fix_task_id) {
        if (!owner.root_cause_md) {
          return problem(409, 'a fix task needs the root cause', 'NO_ROOT_CAUSE')
        }
        owner.fix_task_id = `task-${owner.number}`
        owner.fix_task_title = `Fix: ${owner.title}`
      }
      owner.allowed_moves = movesFrom(owner.status)
      owner.version += 1
      return json(owner)
    }
    const sig = /^\/api\/v1\/incidents\/([^/]+)\/(signals|sources:collect)(?:\/([^/]+))?$/.exec(
      path,
    )
    if (sig) {
      const owner = state.items.find((x) => x.id === sig[1])
      if (!owner) return problem(404, 'not found', 'NOT_FOUND')
      const list = (state.signals[owner.id] ??= [])
      if (sig[2] === 'sources:collect') return json(null, 202)
      if (request.method === 'POST') {
        const added = signal(list.length + 100, { ...(body as Partial<Signal>), added_by: 'me' })
        list.push(added)
        return json(added, 201)
      }
      if (request.method === 'PATCH') {
        const found = list.find((x) => x.id === sig[3])
        if (!found) return problem(404, 'not found', 'NOT_FOUND')
        Object.assign(found, body)
        return json(found)
      }
      if (request.method === 'DELETE') {
        state.signals[owner.id] = list.filter((x) => x.id !== sig[3])
        return new Response(null, { status: 204 })
      }
      return json({ items: list, sources: owner.sources })
    }
    const analysis =
      /^\/api\/v1\/incidents\/([^/:]+)(?::root-cause|\/(hypotheses|timeline|runs|repro-runs|repos)(?:\/([^/]+))?)$/.exec(
        path,
      )
    if (analysis) {
      const owner = state.items.find((x) => x.id === analysis[1])
      if (!owner) return problem(404, 'not found', 'NOT_FOUND')
      const what = analysis[2]
      const hs = (state.hypotheses[owner.id] ??= [])
      const view = () =>
        json({
          items: hs.map((h) => ({ ...h, root_cause: h.id === owner.root_cause_hypothesis_id })),
          root_cause_md: owner.root_cause_md,
          root_cause_id: owner.root_cause_hypothesis_id,
        })
      if (!what) {
        const id = (body?.hypothesis_id as string | null) ?? null
        const h = hs.find((x) => x.id === id)
        owner.root_cause_hypothesis_id = id
        owner.root_cause_md = h ? h.statement : null
        owner.root_cause = owner.root_cause_md
        if (h) h.status = 'confirmed'
        owner.version += 1
        return view()
      }
      if (what === 'repos') return json(state.repos)
      if (what === 'repro-runs') {
        const runs = (state.runs[owner.id] ??= [])
        const n = runs.filter((r) => r.profile === 'reproducer').length + 1
        const run = investigatorRun(100 + runs.length, {
          number: n,
          profile: 'reproducer',
          hypothesis_id: (body?.hypothesis_id as string | null) ?? null,
          branch: `wa/inv-${owner.number}-repro${n > 1 ? `-${n}` : ''}`,
          repo: String(body?.repo_path ?? ''),
          commit: (body?.commit as string | null) ?? null,
        })
        runs.unshift(run)
        return json(run, 202)
      }
      if (what === 'runs') {
        const runs = (state.runs[owner.id] ??= [])
        if (request.method === 'POST') {
          const run = investigatorRun(runs.length + 1, {
            repo: (body?.repo_path as string | null) ?? null,
          })
          runs.unshift(run)
          return json(run, 202)
        }
        return json({ items: runs })
      }
      if (what === 'hypotheses') {
        if (request.method === 'POST') {
          const h = hypothesis(hs.length + 100, {
            ...(body as Partial<Hypothesis>),
            added_by: 'me',
            run: null,
          })
          hs.push(h)
          return json(h, 201)
        }
        if (request.method === 'PATCH') {
          const h = hs.find((x) => x.id === analysis[3])
          if (!h) return problem(404, 'not found', 'NOT_FOUND')
          if (Number(request.headers.get('if-match')) !== h.version) {
            return problem(412, 'changed meanwhile', 'CONCURRENCY_CONFLICT')
          }
          Object.assign(h, body)
          if (h.added_by === 'agent' && body && !('status' in body)) h.edited = true
          h.version += 1
          return json(h)
        }
        return view()
      }
      const entries = (state.timeline[owner.id] ??= [])
      if (request.method === 'POST') {
        const e = timelineEntry(entries.length + 100, {
          kind: 'me',
          what: String(body?.what),
          url: (body?.url as string | null) ?? null,
        })
        entries.push(e)
        return json(e, 201)
      }
      if (request.method === 'PATCH') {
        const e = entries.find((x) => x.id === analysis[3])
        if (e) Object.assign(e, body)
        return json(e)
      }
      if (request.method === 'DELETE') {
        state.timeline[owner.id] = entries.filter((x) => x.id !== analysis[3])
        return new Response(null, { status: 204 })
      }
      return json({ items: [...entries].sort((a, b) => a.at.localeCompare(b.at)) })
    }
    if (path === '/api/v1/incidents' && request.method === 'GET') {
      const kind = url.searchParams.get('kind')
      const status = url.searchParams.get('status') ?? 'not_closed'
      const items = state.items.filter(
        (x) =>
          (!kind || x.kind === kind) &&
          (status === 'all' ||
            (status === 'not_closed' ? x.status !== 'closed' : x.status === status)),
      )
      return json({ items })
    }
    if (path === '/api/v1/incidents' && request.method === 'POST') {
      const b = body as {
        source: string | null
        title: string | null
        kind: string
        severity: string
      }
      const parsed = b.source ? parseLink(b.source) : null
      const item = investigation(state.items.length + 1, {
        title: b.title ?? parsed?.source.label ?? '',
        kind: (b.kind as Investigation['kind']) ?? parsed?.kind ?? 'bug',
        severity: (b.severity as Investigation['severity']) ?? 'SEV3',
        sources: parsed ? [parsed.source] : [],
      })
      state.items = [item, ...state.items]
      return json(item, 201)
    }
    const one = /^\/api\/v1\/incidents\/([^/]+)(\/sources(?:\/(\d+))?)?$/.exec(path)
    const item = state.items.find((x) => x.id === one?.[1])
    if (!one || !item) return problem(404, 'not found', 'NOT_FOUND')
    if (one[2]) {
      if (request.method === 'POST') {
        const parsed = parseLink(String(body?.link ?? ''))
        if (!parsed)
          return problem(
            422,
            'Not a Jira key or a New Relic, incident.io or Slack link',
            'INVALID_VALUE',
          )
        item.sources = [...item.sources, parsed.source]
      } else {
        item.sources = item.sources.filter((_, i) => i !== Number(one[3]))
      }
      item.version += 1
      return json(item)
    }
    if (request.method === 'PATCH') {
      if (Number(request.headers.get('if-match')) !== item.version) {
        return problem(412, 'changed meanwhile', 'CONCURRENCY_CONFLICT')
      }
      Object.assign(item, body)
      item.allowed_moves = movesFrom(item.status)
      item.version += 1
      return json(item)
    }
    return json(item)
  }
  return { state, fetch }
}
