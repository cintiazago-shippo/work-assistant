/** A small in-memory stand-in for the incidents API (S6.1 page tests). */
import type { Investigation, Source } from '@/modules/incidents/api'

import { json } from './fakeReviews'

const problem = (status: number, detail: string, code: string) =>
  json({ type: 'about:blank', title: detail, status, detail, code }, status)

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
      },
      kind: 'incident',
    }
  }
  const jira = /^([A-Z][A-Z0-9]+-\d+)$/.exec(link)
  if (jira?.[1]) {
    return {
      source: { system: 'jira', key: jira[1], url: '', label: jira[1], detail: '' },
      kind: 'bug',
    }
  }
  return null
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
  const state = { items: [...initial], calls: [] as Call[] }
  const fetch = async (request: Request): Promise<Response | null> => {
    const url = new URL(request.url)
    const path = url.pathname
    if (!path.startsWith('/api/v1/incidents')) return null
    const body = ['POST', 'PATCH'].includes(request.method)
      ? ((await request.json()) as Record<string, unknown>)
      : null
    state.calls.push({ method: request.method, path, body, query: url.search })

    if (path === '/api/v1/incidents/sources:parse') {
      const parsed = parseLink(String(body?.link ?? ''))
      return parsed
        ? json(parsed)
        : problem(422, 'Not a Jira key or a New Relic, incident.io or Slack link', 'INVALID_VALUE')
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
      const b = body as { source: string | null; title: string; kind: string; severity: string }
      const parsed = b.source ? parseLink(b.source) : null
      const item = investigation(state.items.length + 1, {
        title: b.title,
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
      item.version += 1
      return json(item)
    }
    return json(item)
  }
  return { state, fetch }
}
