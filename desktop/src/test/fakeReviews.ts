/** A small in-memory stand-in for the reviews API (S5.2 page and dashboard tests). */
import type { AiReview, Queue, ReviewItem } from '@/modules/reviews/api'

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
    ai: null,
    drafts: 0,
    ...over,
  }
}

export function aiReview(over: Partial<AiReview> = {}): AiReview {
  return {
    id: 'ai1',
    request_id: 'r418',
    run_id: 'run-1',
    state: 'done',
    head_sha: '3f9c2abdeadbeef',
    stale: false,
    checkout: true,
    checkout_note: null,
    summary: 'Verifies both signature headers.',
    risk: 'medium',
    risk_reason: 'Touches request authentication.',
    findings: [
      {
        id: 'f1',
        file: 'webhooks/signing.py',
        line: 46,
        side: 'new',
        severity: 'major',
        category: 'security',
        message: '== on secrets can leak timing.',
        suggested_comment: 'Could we use hmac.compare_digest here?',
        on_diff: true,
        outcome: null,
        draft_id: null,
      },
      {
        id: 'f2',
        file: 'webhooks/signing.py',
        line: 90,
        side: 'new',
        severity: 'nit',
        category: 'style',
        message: 'Long function.',
        suggested_comment: 'Maybe split this?',
        on_diff: false,
        outcome: null,
        draft_id: null,
      },
    ],
    cost_usd: 0.84,
    model: 'opus',
    started_at: '2026-12-21T14:00:00Z',
    finished_at: '2026-12-21T14:03:00Z',
    error: null,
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
    ai: {} as Record<string, AiReview>,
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
    if (!path.startsWith('/api/v1/reviews') && !path.startsWith('/api/v1/agents/runs/')) return null
    const body: unknown =
      request.method === 'POST' && request.headers.get('content-type')?.includes('json')
        ? await request.clone().json()
        : undefined
    state.calls.push({ method: request.method, path, body })
    if (path === '/api/v1/reviews/queue') return json(queue())
    if (path === '/api/v1/reviews/queue/snoozed') return json({ items: state.snoozed })
    const ai = /\/api\/v1\/reviews\/([^/:]+)\/ai-review(:cancel)?$/.exec(path)
    if (ai) {
      const [, id = '', cancel] = ai
      const item = [...state.items, ...state.drafts].find((i) => i.id === id)
      if (request.method === 'POST') {
        const review = cancel
          ? { ...(state.ai[id] ?? aiReview()), state: 'cancelled' }
          : aiReview({
              request_id: id,
              state: 'running',
              findings: [],
              summary: null,
              risk: null,
              cost_usd: null,
            })
        state.ai[id] = review
        if (item) {
          item.ai = {
            id: review.id,
            state: review.state,
            run_id: review.run_id,
            findings: review.findings.length,
            risk: review.risk,
            cost_usd: review.cost_usd,
            model: review.model,
            stale: false,
            error: null,
            open_findings: review.findings.length,
          }
        }
        return json(review, cancel ? 200 : 201)
      }
      return state.ai[id] ? json(state.ai[id]) : json({ detail: 'no AI review yet' }, 404)
    }
    if (path.startsWith('/api/v1/agents/runs/') && path.endsWith('/log')) {
      return json({
        items: [
          {
            seq: 1,
            kind: 'message',
            payload: { text: 'Reading the diff' },
            at: '2026-12-21T14:00:01Z',
          },
          {
            seq: 2,
            kind: 'tool_call',
            payload: { tool: 'Read', input: { file_path: 'webhooks/signing.py' } },
            at: '2026-12-21T14:00:02Z',
          },
        ],
        next_cursor: null,
      })
    }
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
