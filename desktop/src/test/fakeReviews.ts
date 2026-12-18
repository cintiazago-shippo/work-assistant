/** A small in-memory stand-in for the reviews API (S5.2 page and dashboard tests). */
import type { Queue, ReviewItem } from '@/modules/reviews/api'

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })

export function review(n: number, title: string, over: Partial<ReviewItem> = {}): ReviewItem {
  return {
    id: `r${n}`,
    owner: 'goshippo',
    repo: 'webhooks',
    number: n,
    url: `https://github.com/goshippo/webhooks/pull/${n}`,
    title,
    author: 'ana',
    author_is_bot: false,
    to_me: true,
    teams: [],
    requested_at: '2026-12-17T12:00:00Z',
    waiting_hours: 26,
    additions: 412,
    deletions: 88,
    changed_files: 6,
    ci: 'passing',
    labels: [],
    draft: false,
    stacked: 0,
    status: 'pending',
    score: 50,
    reasons: [
      { label: 'Waiting 26 h', points: 26 },
      { label: 'Requested from you', points: 15 },
      { label: 'CI passing', points: 10 },
    ],
    moved: false,
    snooze: null,
    ...over,
  }
}

export interface Call {
  method: string
  path: string
  body: unknown
}

export function fakeReviews(items: ReviewItem[], drafts: ReviewItem[] = []) {
  const state = {
    items: [...items],
    drafts: [...drafts],
    snoozed: [] as ReviewItem[],
    original: [...items],
    synced_at: new Date(Date.now() - 3 * 60_000).toISOString() as string | null,
    sync: { running: false, error: null as string | null, reset_at: null as string | null },
    calls: [] as Call[],
  }
  const queue = (): Queue => ({
    items: state.items,
    drafts: state.drafts,
    snoozed: state.snoozed.length,
    synced_at: state.synced_at,
    sync: state.sync,
  })
  const take = (id: string) => {
    const item = state.items.find((i) => i.id === id)
    state.items = state.items.filter((i) => i.id !== id)
    return item
  }
  async function fetch(request: Request): Promise<Response | null> {
    const path = new URL(request.url).pathname
    if (path === '/api/v1/health') return json({ status: 'ok', version: '0.1.0', database: 'ok' })
    if (!path.startsWith('/api/v1/reviews')) return null
    const body: unknown =
      request.method === 'POST' && request.headers.get('content-type')?.includes('json')
        ? await request.clone().json()
        : undefined
    state.calls.push({ method: request.method, path, body })
    if (path === '/api/v1/reviews/queue') return json(queue())
    if (path === '/api/v1/reviews/queue/snoozed') return json({ items: state.snoozed })
    if (path === '/api/v1/reviews/queue:refresh') {
      state.synced_at = new Date().toISOString()
      return json(queue())
    }
    const [, id, action] = /\/api\/v1\/reviews\/([^/:]+):(\w+)$/.exec(path) ?? []
    if (!id || !action) return json({ detail: 'no route' }, 404)
    if (action === 'snooze') {
      const item = take(id)
      if (item) state.snoozed.push({ ...item, snooze: { until: null, until_new_commits: true } })
    } else if (action === 'unsnooze') {
      const item = state.snoozed.find((i) => i.id === id)
      state.snoozed = state.snoozed.filter((i) => i.id !== id)
      if (item) state.items.push({ ...item, snooze: null })
    } else if (action === 'move') {
      const item = take(id)
      const target = body as { before_id?: string; after_id?: string }
      if (item) {
        const at = state.items.findIndex((i) => i.id === (target.before_id ?? target.after_id))
        state.items.splice(target.before_id ? at : at + 1, 0, { ...item, moved: true })
      }
    } else if (action === 'unmove') {
      state.items = state.original.filter((o) => state.items.some((i) => i.id === o.id))
    }
    return json(queue())
  }
  return { state, fetch }
}
