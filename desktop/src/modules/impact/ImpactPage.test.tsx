import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import type {
  Deck,
  ImportStatus,
  Numbers,
  Rating,
  Report,
  ReportDelivery,
  ReviewDone,
  Slide,
} from './api'

import { featureModule } from '.'

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })

const numbers = (over: Partial<Numbers> = {}): Numbers => ({
  prs_merged: 2,
  prs_reviewed: 1,
  repos: 1,
  additions: 150,
  deletions: 30,
  files: 4,
  tests_pct: 50,
  median_cycle_time_s: 2 * 86400,
  median_review_rounds: 2,
  tickets_done: 3,
  tasks_done: 1,
  agent_runs: 4,
  agent_cost_usd: 0.42,
  ...over,
})

const rating = (over: Partial<Rating> = {}): Rating => ({
  level: 'medium',
  state: 'rated',
  ai_level: 'medium',
  reason: 'Two layers of one service, 33% tests',
  model: 'Sonnet',
  cost_usd: 0.03,
  rated_at: '2026-11-11T09:00:00Z',
  my_level: null,
  error: null,
  ...over,
})

const unrated = (over: Partial<Rating> = {}): Rating =>
  rating({
    level: null,
    state: 'unrated',
    ai_level: null,
    reason: null,
    model: null,
    cost_usd: 0,
    rated_at: null,
    ...over,
  })

const review: ReviewDone = {
  id: 'r1',
  external_id: 'goshippo/api#9',
  url: 'https://github.com/goshippo/api/pull/9',
  title: 'Fix the label cache',
  repo: 'goshippo/api',
  author: 'ana',
  states: ['COMMENTED', 'APPROVED'],
  comments: 3,
  first_review_at: '2026-11-12T12:00:00Z',
  first_response_s: 5 * 3600,
  pr_state: 'merged',
}

const reportDelivery = (over: Partial<ReportDelivery>): ReportDelivery => ({
  id: 'x',
  kind: 'pr',
  ref: 'goshippo/docs#12',
  title: 'Onboarding guide refresh',
  url: 'https://github.com/goshippo/docs/pull/12',
  done_at: '2026-11-06T18:00:00Z',
  issue_type: null,
  points: null,
  group_kind: 'repo',
  group_key: 'goshippo/docs',
  is_epic: false,
  task: null,
  rating: unrated(),
  pinned: false,
  hidden: false,
  note: null,
  version: 1,
  additions: 2900,
  deletions: 40,
  files: 8,
  test_files: 0,
  repos: ['goshippo/docs'],
  stacked: false,
  cycle_time_s: 2 * 86400,
  review_rounds: 1,
  review_comments: 0,
  reviewers: [],
  prs: [],
  ...over,
})

let report: Report
const baseReport = (): Report => ({
  deliveries: [
    reportDelivery({
      id: 'e1',
      kind: 'ticket',
      ref: 'CET-60',
      title: 'Carrier rate caching',
      url: 'https://shippo.atlassian.net/browse/CET-60',
      done_at: '2026-11-28T18:00:00Z',
      issue_type: 'Epic',
      group_kind: 'epic',
      group_key: 'CET-60',
      is_epic: true,
      rating: rating({ level: 'high', ai_level: 'high', reason: 'Two services' }),
      additions: 0,
      deletions: 0,
      files: 0,
      repos: [],
      cycle_time_s: null,
      review_rounds: 0,
    }),
    reportDelivery({
      id: 'k1',
      kind: 'ticket',
      ref: 'CET-102',
      title: 'Rate cache warm-up on deploy',
      url: 'https://shippo.atlassian.net/browse/CET-102',
      done_at: '2026-11-24T18:00:00Z',
      issue_type: 'Story',
      points: 5,
      group_kind: 'epic',
      group_key: 'CET-60',
      task: { id: 't1', title: 'Warm the cache' },
      rating: rating({
        level: 'very_high',
        ai_level: 'very_high',
        reason: 'Deploy path of two services',
      }),
      version: 7,
      additions: 1240,
      deletions: 380,
      files: 46,
      test_files: 14,
      repos: ['goshippo/rating', 'goshippo/rateService'],
      stacked: true,
      cycle_time_s: 6 * 86400,
      review_rounds: 2,
      review_comments: 14,
      reviewers: ['ana', 'bob'],
      prs: [
        {
          id: 'p1',
          external_id: 'goshippo/rating#233',
          title: 'Warm the cache after deploy',
          url: 'https://github.com/goshippo/rating/pull/233',
          repo: 'goshippo/rating',
          additions: 1000,
          deletions: 300,
          merged_at: '2026-11-20T18:00:00Z',
          version: 2,
          rating: rating({ level: 'high', ai_level: 'high' }),
        },
        {
          id: 'p2',
          external_id: 'goshippo/rateService#87',
          title: 'Expose warm-up endpoint',
          url: 'https://github.com/goshippo/rateService/pull/87',
          repo: 'goshippo/rateService',
          additions: 240,
          deletions: 80,
          merged_at: '2026-11-22T18:00:00Z',
          version: 1,
          rating: unrated(),
        },
      ],
    }),
    reportDelivery({
      id: 's1',
      pinned: true,
      note: 'Fixed onboarding for partners',
      rating: rating({ level: 'low', ai_level: 'medium', my_level: 'low', reason: 'Docs only' }),
    }),
    reportDelivery({
      id: 's2',
      ref: 'goshippo/ci-config#77',
      title: 'Bump Node to 22',
      group_key: 'goshippo/ci-config',
      hidden: true,
      done_at: '2026-11-15T18:00:00Z',
      rating: rating({ level: 'medium', ai_level: 'medium' }),
    }),
  ],
  complexity: {
    prs: { low: 1, medium: 1, high: 1, very_high: 0, unrated: 1 },
    tickets: { low: 0, medium: 0, high: 1, very_high: 1, unrated: 0 },
    weighted: 11,
    deliveries: 4,
    unrated: 0,
    previous_weighted: 8,
    previous_deliveries: 3,
  },
  epics: [
    {
      kind: 'epic',
      key: 'CET-60',
      title: 'CET-60 Carrier rate caching',
      url: 'https://shippo.atlassian.net/browse/CET-60',
      header_id: 'e1',
      tickets: 2,
      prs: 2,
      repos: ['goshippo/rateService', 'goshippo/rating'],
      weighted: 8,
      delivery_ids: ['k1'],
    },
    {
      kind: 'repo',
      key: 'goshippo/docs',
      title: 'No ticket · goshippo/docs',
      url: null,
      header_id: null,
      tickets: 0,
      prs: 1,
      repos: ['goshippo/docs'],
      weighted: 1,
      delivery_ids: ['s1'],
    },
  ],
  reviews: {
    prs: 5,
    comments: 21,
    median_first_response_s: 5 * 3600,
    by_author: [
      { author: 'ana', prs: 2, comments: 9 },
      { author: 'bob', prs: 1, comments: 4 },
      { author: 'cid', prs: 1, comments: 4 },
      { author: 'dee', prs: 1, comments: 4 },
    ],
  },
})

/** The ith element, failing the test when there isn't one. */
function at(items: HTMLElement[], i: number): HTMLElement {
  const item = items[i]
  if (!item) throw new Error(`no item ${i}`)
  return item
}

let whatsNext: string | null = null
const slide = (over: Partial<Slide>): Slide => ({
  kind: 'title',
  heading: '',
  subheading: null,
  name: null,
  tiles: [],
  prs: null,
  tickets: null,
  weighted: null,
  weighted_change: null,
  deliveries: null,
  cards: [],
  items: [],
  level: null,
  url: null,
  more: 0,
  groups: [],
  authors: [],
  whats_next: null,
  ...over,
})
const deck: Deck = {
  title: 'Impact · November 2026',
  footer: 'Cintia Zago · AI-assisted rating, reviewed by me',
  slides: [
    slide({ heading: 'November 2026', subheading: 'Nov 1 – Nov 30, 2026', name: 'Cintia Zago' }),
    slide({
      kind: 'summary',
      heading: 'What I delivered',
      tiles: [
        { label: 'PRs merged', value: '3', change: { text: '▲ 50% vs 2', tone: 'up', good: true } },
      ],
    }),
    slide({
      kind: 'highlights',
      heading: 'Highlights',
      subheading: 'The hardest work delivered in November 2026, pinned and annotated by me.',
      cards: [
        {
          id: 's1',
          ref: 'goshippo/docs#12',
          title: 'Onboarding guide refresh',
          url: 'https://github.com/goshippo/docs/pull/12',
          level: 'low',
          reason: 'Docs only',
          note: 'Fixed onboarding for partners',
          signals: '1 repo · 8 files · 2.0 days',
        },
      ],
    }),
    slide({
      kind: 'closing',
      heading: 'Wrapping up',
      deliveries: 4,
      weighted: 11,
      whats_next: 'Webhooks v2',
    }),
  ],
}

let status: ImportStatus
let calls: { method: string; path: string; search: string; body?: unknown }[] = []

const LEVELS = [
  { level: 'low', label: 'Low', weight: 1, definition: 'A small, local change in familiar code.' },
  { level: 'medium', label: 'Medium', weight: 2, definition: 'A feature across a few files.' },
  { level: 'high', label: 'High', weight: 3, definition: 'Cross-cutting work.' },
  { level: 'very_high', label: 'Very high', weight: 5, definition: 'A new system.' },
]

let exportFails = false

beforeEach(() => {
  calls = []
  exportFails = false
  report = baseReport()
  whatsNext = null
  status = {
    running: false,
    step: null,
    last_success_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
    last_error: null,
    retry_at: null,
    prs: 2,
    reviews: 1,
    backfilled: true,
    tickets: 3,
    jira_error: null,
    rating: null,
  }
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const body: unknown = request.method === 'PUT' ? await request.clone().json() : undefined
    calls.push({ method: request.method, path: url.pathname, search: url.search, body })
    const update = (id: string, change: (r: Rating) => Rating) => {
      report = {
        ...report,
        deliveries: report.deliveries.map((d) =>
          d.id === id
            ? { ...d, rating: change(d.rating), version: d.version + 1 }
            : {
                ...d,
                prs: d.prs.map((p) => (p.id === id ? { ...p, rating: change(p.rating) } : p)),
              },
        ),
      }
      const d = report.deliveries.find((x) => x.id === id)
      return { id, version: d?.version ?? 1, rating: d?.rating }
    }
    const levelPath = /^\/api\/v1\/impact\/deliveries\/([^/]+)\/level$/.exec(url.pathname)
    if (levelPath?.[1]) {
      const { level } = body as { level: Rating['my_level'] }
      return json(
        update(levelPath[1], (r) => ({ ...r, my_level: level, level: level ?? r.ai_level })),
      )
    }
    const ratePath = /^\/api\/v1\/impact\/deliveries\/([^/]+):rate$/.exec(url.pathname)
    if (ratePath?.[1]) {
      return new Response(JSON.stringify(update(ratePath[1], (r) => ({ ...r, state: 'rating' }))), {
        status: 202,
        headers: { 'content-type': 'application/json' },
      })
    }
    const curation = /^\/api\/v1\/impact\/deliveries\/([^/]+)\/curation$/.exec(url.pathname)
    if (curation) {
      const change = body as Partial<ReportDelivery>
      report = {
        ...report,
        deliveries: report.deliveries.map((d) =>
          d.id === curation[1] ? { ...d, ...change, version: d.version + 1 } : d,
        ),
      }
      const d = report.deliveries.find((x) => x.id === curation[1])
      return json({
        id: d?.id,
        version: d?.version,
        pinned: d?.pinned,
        hidden: d?.hidden,
        note: d?.note,
      })
    }
    if (url.pathname === '/api/v1/impact/whats-next') {
      if (request.method === 'PUT') whatsNext = (body as { text: string }).text.trim() || null
      return json({ text: whatsNext })
    }
    if (url.pathname === '/api/v1/impact/deck.pptx') {
      if (exportFails)
        return new Response(
          JSON.stringify({ title: 'Boom', status: 500, code: 'X', detail: 'Boom' }),
          {
            status: 500,
            headers: { 'content-type': 'application/problem+json' },
          },
        )
      return new Response(new Uint8Array([80, 75, 3, 4]), {
        headers: {
          'content-type':
            'application/vnd.openxmlformats-officedocument.presentationml.presentation',
          'content-disposition': 'attachment; filename="Impact November 2026.pptx"',
        },
      })
    }
    switch (url.pathname) {
      case '/api/v1/impact/deck':
        return json(deck)
      case '/api/v1/impact/report':
        return json(report)
      case '/api/v1/impact/levels':
        return json(LEVELS)
      case '/api/v1/impact/status':
        return json(status)
      case '/api/v1/impact:refresh':
        status = { ...status, running: true, step: 'Importing December 2026…' }
        return json(status)
      case '/api/v1/impact/reviews':
        return json([review])
      case '/api/v1/impact/summary':
        return json({
          first: '2026-11-01',
          last: '2026-11-30',
          numbers: numbers(),
          previous_first: '2026-10-01',
          previous_last: '2026-10-31',
          previous: numbers({ prs_merged: 1, median_cycle_time_s: 3 * 86400 }),
        })
      case '/api/v1/health':
        return json({ status: 'ok', version: '0.1.0', database: 'ok' })
      default:
        return json({ detail: 'not here' })
    }
  })
})

describe('Impact (S3.5.1, S3.5.4)', () => {
  it('opens on the Overview: summary, complexity, weighted delivery and the rating note', async () => {
    renderShell([featureModule], '/impact')
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(screen.getByRole('button', { name: 'Last month' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await waitFor(() => expect(within(summary).getByText('▲ from 1')).toBeInTheDocument())
    expect(within(summary).getByText('▼ from 3d')).toHaveClass('text-emerald-700')

    const complexity = screen.getByRole('region', { name: 'Complexity' })
    expect(
      within(complexity).getByRole('img', {
        name: 'Pull requests merged: Low 1, Medium 1, High 1, not rated 1',
      }),
    ).toBeInTheDocument()
    expect(
      within(complexity).getByRole('img', { name: 'Jira tickets done: High 1, Very high 1' }),
    ).toBeInTheDocument()
    expect(within(complexity).getByTestId('weighted')).toHaveTextContent('11')
    expect(within(complexity).getByText('▲ 38% vs 8')).toBeInTheDocument()
    expect(
      within(complexity).getByText(/from 4 deliveries · ▲ 33% vs 3 in count/),
    ).toBeInTheDocument()
    expect(
      within(complexity).getByText(/2 tickets with their PRs, each counted once/),
    ).toBeInTheDocument()
    expect(screen.getByText('Ratings: AI-assisted, reviewed by me')).toBeInTheDocument()

    const summaryCall = calls.find((c) => c.path === '/api/v1/impact/report')
    expect(summaryCall?.search).toContain('compare=true')
    expect(screen.getByText(/Synced 2 h ago/)).toBeInTheDocument()
  })

  it('highlights: pinned first, then hardest; hidden ones stay out until asked', async () => {
    renderShell([featureModule], '/impact')
    const highlights = await screen.findByRole('region', { name: 'Highlights' })
    const rows = within(highlights).getAllByRole('listitem')
    expect(rows.map((r) => r.getAttribute('aria-label'))).toEqual([
      'Onboarding guide refresh',
      'Rate cache warm-up on deploy',
      'Carrier rate caching',
    ])
    expect(within(at(rows, 0)).getByText('Pinned')).toBeInTheDocument()
    expect(
      within(at(rows, 0)).getByText('My note: Fixed onboarding for partners'),
    ).toBeInTheDocument()
    expect(within(at(rows, 1)).getByText('Deploy path of two services')).toBeInTheDocument()
    expect(
      within(at(rows, 1)).getByText(/CET-102 · 2 PRs in rating, rateService · task in the app/),
    ).toBeInTheDocument()
    expect(
      within(at(rows, 1)).getByText(
        '+1,240 −380 · 46 files · 2 repos · stacked · 6d · 2 review rounds',
      ),
    ).toBeInTheDocument()

    const user = userEvent.setup()
    await user.click(within(highlights).getByRole('button', { name: 'Show 1 hidden' }))
    expect(within(highlights).getByRole('listitem', { name: 'Bump Node to 22' })).toHaveTextContent(
      'Hidden',
    )
  })

  it('Pin, Note and Hide curate a highlight', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const highlights = await screen.findByRole('region', { name: 'Highlights' })
    await user.click(
      within(highlights).getByRole('button', { name: 'Pin Rate cache warm-up on deploy' }),
    )
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT')).toMatchObject({
        path: '/api/v1/impact/deliveries/k1/curation',
        body: { pinned: true },
      }),
    )
    const row = await within(highlights).findByRole('listitem', {
      name: 'Rate cache warm-up on deploy',
    })
    expect(within(row).getByText('Pinned')).toBeInTheDocument()

    await user.click(within(row).getByRole('button', { name: 'Note Rate cache warm-up on deploy' }))
    await user.type(
      within(row).getByRole('textbox', { name: 'My note for the presentation' }),
      'Cut p95 latency',
    )
    await user.click(within(row).getByRole('button', { name: 'Save note' }))
    expect(await within(highlights).findByText('My note: Cut p95 latency')).toBeInTheDocument()

    await user.click(within(highlights).getByRole('button', { name: 'Hide Carrier rate caching' }))
    await waitFor(() =>
      expect(
        within(highlights).queryByRole('listitem', { name: 'Carrier rate caching' }),
      ).not.toBeInTheDocument(),
    )
    expect(within(highlights).getByRole('button', { name: 'Show 2 hidden' })).toBeInTheDocument()
  })

  it('By epic: the Epic heads its group; a row opens the delivery panel; Esc closes it', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('tab', { name: /By epic/ }))
    const group = screen.getByRole('region', { name: 'CET-60 Carrier rate caching' })
    expect(within(group).getByRole('button', { name: 'Open the Epic CET-60' })).toHaveTextContent(
      'High',
    )
    expect(
      within(group).getByText(
        /Epic done Nov 28 · 2 tickets · 2 PRs · 2 repos · weighted 8 \(the Epic counts once\)/,
      ),
    ).toBeInTheDocument()
    const rows = within(group).getAllByRole('row')
    expect(rows.map((r) => r.getAttribute('aria-label'))).toEqual([
      null,
      'Rate cache warm-up on deploy',
    ])
    expect(screen.getByRole('region', { name: 'No ticket · goshippo/docs' })).toBeInTheDocument()

    await user.click(
      within(group).getByRole('button', { name: /CET-102 Rate cache warm-up on deploy/ }),
    )
    const panel = await screen.findByRole('region', {
      name: 'Delivery: Rate cache warm-up on deploy',
    })
    expect(within(panel).getByText('Deploy path of two services')).toBeInTheDocument()
    expect(within(panel).getByText('+1,240 −380 · 46 files (14 tests)')).toBeInTheDocument()
    expect(within(panel).getByText('Task: Warm the cache')).toBeInTheDocument()
    const prs = within(panel).getByRole('region', { name: 'Pull requests' })
    expect(
      within(prs).getByRole('button', { name: /Complexity of Warm the cache after deploy: High/ }),
    ).toBeInTheDocument()
    expect(
      within(prs).getByRole('button', { name: 'Rate Expose warm-up endpoint' }),
    ).toBeInTheDocument()

    await user.click(within(panel).getByRole('button', { name: 'High' }))
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT')).toMatchObject({
        path: '/api/v1/impact/deliveries/k1/level',
        body: { level: 'high', version: 7 },
      }),
    )
    await user.click(within(panel).getByRole('button', { name: 'Pin' }))
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'PUT').at(-1)).toMatchObject({
        path: '/api/v1/impact/deliveries/k1/curation',
        body: { pinned: true },
      }),
    )

    await user.keyboard('{Escape}')
    await waitFor(() =>
      expect(screen.queryByRole('region', { name: /Delivery: / })).not.toBeInTheDocument(),
    )
  })

  it('By complexity lists every delivery, hardest first', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('tab', { name: /By complexity/ }))
    const table = screen.getByRole('table', { name: 'Deliveries by complexity' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.getAttribute('aria-label'))).toEqual([
      'Rate cache warm-up on deploy',
      'Carrier rate caching',
      'Bump Node to 22',
      'Onboarding guide refresh',
    ])
    expect(within(at(rows, 3)).getByText(/rated by me \(AI said Medium\)/)).toBeInTheDocument()
    expect(within(at(rows, 2)).getByText('hidden')).toBeInTheDocument()
  })

  it('a Jira problem shows next to Refresh', async () => {
    status = { ...status, jira_error: 'Jira: connect Atlassian in Settings → Integrations' }
    renderShell([featureModule], '/impact')
    expect(await screen.findByText(/connect Atlassian/)).toBeInTheDocument()
  })

  it('the Reviews tab lists my reviews; the Overview sums them by author', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const where = await screen.findByRole('region', { name: 'Where the work went' })
    expect(within(where).getByText('1 other')).toBeInTheDocument()
    await user.click(within(where).getByRole('button', { name: 'All 5 →' }))
    const row = await screen.findByRole('row', { name: 'Fix the label cache' })
    expect(within(row).getByText('commented, approved')).toBeInTheDocument()
    expect(within(row).getByText('5h')).toBeInTheDocument()
  })

  it('Refresh starts the import and shows its progress', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('button', { name: 'Refresh' }))
    expect(await screen.findByText('Importing December 2026…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeDisabled()
  })

  it('before the first import: explains what it reads, and errors show', async () => {
    status = {
      ...status,
      backfilled: false,
      last_success_at: null,
      last_error: 'GitHub refused gh’s token. Sign in with `gh auth login`',
    }
    renderShell([featureModule], '/impact')
    expect(await screen.findByText('What you delivered, from GitHub')).toBeInTheDocument()
    expect(screen.getByText(/gh auth login/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Import from GitHub' })).toBeEnabled()
  })
})

describe('Complexity rating (S3.5.3)', () => {
  const complexityTab = async (user: ReturnType<typeof userEvent.setup>) => {
    await user.click(await screen.findByRole('tab', { name: /By complexity/ }))
    return screen.getByRole('table', { name: 'Deliveries by complexity' })
  }

  it('the level chip opens the rating; my level wins and the AI level stays visible', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const table = await complexityTab(user)
    const row = within(table).getByRole('row', { name: 'Bump Node to 22' })
    await user.click(within(row).getByRole('button', { name: /Complexity of .*: Medium$/ }))

    const popover = screen.getByRole('dialog', { name: 'Complexity of Bump Node to 22' })
    expect(within(popover).getByText('Two layers of one service, 33% tests')).toBeInTheDocument()
    expect(within(popover).getByText('Sonnet · rated Nov 11 · $0.03')).toBeInTheDocument()
    expect(within(popover).getByRole('button', { name: 'Clear my level' })).toBeDisabled()

    await user.click(within(popover).getByRole('button', { name: 'Low' }))
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT')).toMatchObject({
        path: '/api/v1/impact/deliveries/s2/level',
        body: { level: 'low', version: 1 },
      }),
    )
    expect(await screen.findByText('rated by me (AI said Medium)')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Clear my level' }))
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'PUT').at(-1)?.body).toEqual({
        level: null,
        version: 2,
      }),
    )
  })

  it('Re-rate starts a run; the info button shows what the levels mean; Esc closes', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const table = await complexityTab(user)
    const row = within(table).getByRole('row', { name: 'Bump Node to 22' })
    await user.click(within(row).getByRole('button', { name: /Complexity of/ }))
    const popover = screen.getByRole('dialog')
    await user.click(within(popover).getByRole('button', { name: 'What the levels mean' }))
    expect(await within(popover).findByText('A new system.')).toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(within(row).getByRole('button', { name: /Complexity of/ })).toHaveFocus()

    await user.click(within(row).getByRole('button', { name: /Complexity of/ }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Re-rate' }))
    expect(
      calls.some((c) => c.method === 'POST' && c.path === '/api/v1/impact/deliveries/s2:rate'),
    ).toBe(true)
  })

  it('unrated items show Rate, failed ones say why, running ones say Rating…', async () => {
    const user = userEvent.setup()
    report = {
      ...report,
      deliveries: report.deliveries.map((d) =>
        d.id === 's2'
          ? { ...d, rating: unrated({ state: 'failed', error: 'the run timed out' }) }
          : d,
      ),
    }
    renderShell([featureModule], '/impact')
    const table = await complexityTab(user)
    const failed = within(table).getByRole('row', { name: 'Bump Node to 22' })
    expect(within(failed).getByRole('button', { name: 'Rate Bump Node to 22' })).toHaveAttribute(
      'title',
      'The rating failed: the run timed out',
    )
    await user.click(within(failed).getByRole('button', { name: 'Rate Bump Node to 22' }))
    expect(
      calls.some((c) => c.method === 'POST' && c.path === '/api/v1/impact/deliveries/s2:rate'),
    ).toBe(true)
    expect(await within(failed).findByText('Rating…')).toBeInTheDocument()
  })

  it('shows how far the ratings are next to Refresh', async () => {
    status = {
      ...status,
      rating: {
        waiting: 170,
        rating: 3,
        rated: 12,
        failed: 1,
        spent_today_usd: 1.4,
        daily_cap_usd: 5,
      },
    }
    renderShell([featureModule], '/impact')
    expect(await screen.findByText('Rating 12 of 186 · $1.40 of $5 today')).toBeInTheDocument()
  })
})

describe('Present mode (S3.5.5)', () => {
  it('Present walks through the slides with the keyboard; Esc comes back', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('button', { name: /^Present/ }))
    const present = await screen.findByRole('dialog', { name: 'Present mode' })
    expect(
      await within(present).findByRole('region', { name: 'November 2026, slide 1 of 4' }),
    ).toBeInTheDocument()
    expect(
      within(present).getByText('Cintia Zago · AI-assisted rating, reviewed by me'),
    ).toBeInTheDocument()
    const deckCall = calls.find((c) => c.path === '/api/v1/impact/deck')
    expect(deckCall?.search).toContain('previous_from=')

    await user.keyboard('{ArrowRight}')
    expect(within(present).getByText('▲ 50% vs 2')).toBeInTheDocument()
    await user.keyboard(' ')
    const highlights = within(present).getByRole('region', { name: 'Highlights, slide 3 of 4' })
    expect(within(highlights).getByText('Fixed onboarding for partners')).toBeInTheDocument()
    expect(within(highlights).getByRole('link', { name: 'goshippo/docs #12 ↗' })).toHaveAttribute(
      'href',
      'https://github.com/goshippo/docs/pull/12',
    )
    await user.keyboard('{End}')
    expect(within(present).getByText('Webhooks v2')).toBeInTheDocument()
    await user.keyboard('{ArrowRight}') // stays on the last one
    expect(within(present).getByRole('img', { name: 'Slide 4 of 4' })).toBeInTheDocument()
    await user.keyboard('{Home}')
    expect(within(present).getByRole('img', { name: 'Slide 1 of 4' })).toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Present mode' })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Highlights' })).toBeInTheDocument()
  })

  it('Ctrl+Shift+P presents too', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await screen.findByRole('region', { name: 'Highlights' })
    await user.keyboard('{Control>}{Shift>}P{/Shift}{/Control}')
    expect(await screen.findByRole('dialog', { name: 'Present mode' })).toBeInTheDocument()
  })

  it("What's next is saved for the period on the Overview", async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const box = await screen.findByRole('region', { name: "What's next" })
    await user.type(within(box).getByRole('textbox'), 'Roll out webhooks v2')
    await user.click(within(box).getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(
        calls.find((c) => c.method === 'PUT' && c.path === '/api/v1/impact/whats-next'),
      ).toMatchObject({
        body: { text: 'Roll out webhooks v2' },
      }),
    )
    const put = calls.find((c) => c.path === '/api/v1/impact/whats-next' && c.method === 'PUT')
    expect(put?.search).toMatch(/from=\d{4}-\d{2}-01&to=/)
  })
})

describe('Export .pptx (S3.5.6)', () => {
  const stubBridge = (savedPath: string | null) => {
    const bridge = {
      saveDeck: vi.fn(async () => savedPath),
      openSavedFile: vi.fn(async () => {}),
      showSavedFile: vi.fn(async () => {}),
    }
    vi.stubGlobal('workAssistant', bridge)
    return bridge
  }

  it('saves the deck where I choose; then Open and Show in folder', async () => {
    const bridge = stubBridge('/Users/me/Downloads/Impact November 2026.pptx')
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('button', { name: 'Export .pptx' }))

    const note = await screen.findByRole('status', { name: 'Export' })
    expect(note).toHaveTextContent('Saved Impact November 2026.pptx')
    expect(bridge.saveDeck).toHaveBeenCalledWith(
      'Impact November 2026.pptx',
      new Uint8Array([80, 75, 3, 4]),
    )
    const call = calls.find((c) => c.path === '/api/v1/impact/deck.pptx')
    expect(call?.search).toMatch(/from=\d{4}-\d{2}-01&to=.*compare=true&previous_from=/)

    await user.click(within(note).getByRole('button', { name: 'Open' }))
    expect(bridge.openSavedFile).toHaveBeenCalledWith(
      '/Users/me/Downloads/Impact November 2026.pptx',
    )
    await user.click(within(note).getByRole('button', { name: 'Show in folder' }))
    expect(bridge.showSavedFile).toHaveBeenCalledWith(
      '/Users/me/Downloads/Impact November 2026.pptx',
    )
    await user.click(within(note).getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByRole('status', { name: 'Export' })).not.toBeInTheDocument()
  })

  it('cancelling the Save dialog leaves no note', async () => {
    const bridge = stubBridge(null)
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('button', { name: 'Export .pptx' }))
    await waitFor(() => expect(bridge.saveDeck).toHaveBeenCalled())
    expect(screen.getByRole('button', { name: 'Export .pptx' })).toBeEnabled()
    expect(screen.queryByRole('status', { name: 'Export' })).not.toBeInTheDocument()
  })

  it('an error is shown and nothing is saved', async () => {
    const bridge = stubBridge('/x.pptx')
    exportFails = true
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('button', { name: 'Export .pptx' }))
    expect(await screen.findByRole('alert', { name: 'Export' })).toHaveTextContent(
      "Couldn't export: Boom",
    )
    expect(bridge.saveDeck).not.toHaveBeenCalled()
  })
})
