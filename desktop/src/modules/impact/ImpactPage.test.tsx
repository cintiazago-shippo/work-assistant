import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import type { Delivery, ImportStatus, JiraTicket, Numbers, Rating, ReviewDone } from './api'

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

let delivery: Delivery
const baseDelivery: Delivery = {
  id: 'd1',
  external_id: 'goshippo/rating#233',
  url: 'https://github.com/goshippo/rating/pull/233',
  title: 'Rate shopping by zone',
  repo: 'goshippo/rating',
  opened_at: '2026-11-08T08:00:00Z',
  merged_at: '2026-11-10T18:00:00Z',
  stacked: true,
  additions: 120,
  deletions: 30,
  files: 3,
  test_files: 1,
  cycle_time_s: 2 * 86400 + 12 * 3600,
  review_rounds: 2,
  review_comments: 2,
  reviewers: ['bob'],
  jira_keys: ['ATP-9001'],
  task: { id: 't1', title: 'Parse events' },
  rating: rating(),
  version: 3,
}

let ticket: JiraTicket
const baseTicket: JiraTicket = {
  id: 'j1',
  key: 'ATP-9000',
  url: 'https://shippo.atlassian.net/browse/ATP-9000',
  title: 'Royal Mail webhooks',
  issue_type: 'Epic',
  priority: 'High',
  points: null,
  project: 'ATP',
  epic_key: null,
  epic_title: null,
  role: 'copilot',
  resolved_at: '2026-11-20T18:00:00Z',
  prs: [
    {
      external_id: 'goshippo/rating#233',
      title: 'Rate shopping by zone',
      url: 'https://github.com/goshippo/rating/pull/233',
      additions: 120,
      deletions: 30,
    },
  ],
  task: null,
  rating: unrated(),
  version: 1,
}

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

let status: ImportStatus
let calls: { method: string; path: string; search: string; body?: unknown }[] = []

const LEVELS = [
  { level: 'low', label: 'Low', weight: 1, definition: 'A small, local change in familiar code.' },
  { level: 'medium', label: 'Medium', weight: 2, definition: 'A feature across a few files.' },
  { level: 'high', label: 'High', weight: 3, definition: 'Cross-cutting work.' },
  { level: 'very_high', label: 'Very high', weight: 5, definition: 'A new system.' },
]

beforeEach(() => {
  calls = []
  delivery = { ...baseDelivery }
  ticket = { ...baseTicket }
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
    const body = request.method === 'PUT' ? await request.clone().json() : undefined
    calls.push({ method: request.method, path: url.pathname, search: url.search, body })
    if (url.pathname === `/api/v1/impact/deliveries/${delivery.id}/level`) {
      const { level } = body as { level: Rating['my_level'] }
      delivery = {
        ...delivery,
        version: delivery.version + 1,
        rating: { ...delivery.rating, my_level: level, level: level ?? delivery.rating.ai_level },
      }
      return json({ id: delivery.id, version: delivery.version, rating: delivery.rating })
    }
    if (url.pathname.endsWith(':rate')) {
      const going = (r: Rating): Rating => ({ ...r, state: 'rating' })
      let answer: { id: string; version: number; rating: Rating }
      if (url.pathname.includes(ticket.id)) {
        ticket = { ...ticket, rating: going(ticket.rating) }
        answer = { id: ticket.id, version: ticket.version, rating: ticket.rating }
      } else {
        delivery = { ...delivery, rating: going(delivery.rating) }
        answer = { id: delivery.id, version: delivery.version, rating: delivery.rating }
      }
      return new Response(JSON.stringify(answer), {
        status: 202,
        headers: { 'content-type': 'application/json' },
      })
    }
    switch (url.pathname) {
      case '/api/v1/impact/levels':
        return json(LEVELS)
      case '/api/v1/impact/status':
        return json(status)
      case '/api/v1/impact:refresh':
        status = { ...status, running: true, step: 'Importing December 2026…' }
        return json(status)
      case '/api/v1/impact/deliveries':
        return json([delivery])
      case '/api/v1/impact/reviews':
        return json([review])
      case '/api/v1/impact/tickets':
        return json([ticket])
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

describe('Impact (S3.5.1)', () => {
  it('shows last month by default: summary with changes and the PRs with size and flow', async () => {
    renderShell([featureModule], '/impact')
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(screen.getByRole('button', { name: 'Last month' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await waitFor(() => expect(within(summary).getByText('▲ from 1')).toBeInTheDocument())
    // Cycle time went down: better
    expect(within(summary).getByText('▼ from 3d')).toHaveClass('text-emerald-700')
    expect(within(summary).getByText('180')).toBeInTheDocument() // lines changed

    const row = await screen.findByRole('row', { name: 'Rate shopping by zone' })
    expect(within(row).getByText('stacked')).toBeInTheDocument()
    expect(within(row).getByText('2d 12h')).toBeInTheDocument()
    expect(screen.getByText(/Synced 2 h ago/)).toBeInTheDocument()

    const summaryCall = calls.find((c) => c.path === '/api/v1/impact/summary')
    expect(summaryCall?.search).toContain('compare=true')
    expect(summaryCall?.search).toContain('previous_from=')
  })

  it('the Tickets tab lists my tickets with their PRs; PRs show their ticket and task', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const prRow = await screen.findByRole('row', { name: 'Rate shopping by zone' })
    expect(within(prRow).getByText('ATP-9001 · task: Parse events')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: /Tickets/ }))
    const row = await screen.findByRole('row', { name: 'ATP-9000 Royal Mail webhooks' })
    expect(within(row).getByText('Epic')).toBeInTheDocument()
    expect(within(row).getByText('copilot')).toBeInTheDocument()
    expect(within(row).getByRole('link', { name: '#233' })).toBeInTheDocument()
    expect(screen.getByText('$0.42')).toBeInTheDocument()
  })

  it('a Jira problem shows next to Refresh', async () => {
    status = { ...status, jira_error: 'Jira: connect Atlassian in Settings → Integrations' }
    renderShell([featureModule], '/impact')
    expect(await screen.findByText(/connect Atlassian/)).toBeInTheDocument()
  })

  it('the Reviews tab lists my reviews', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    await user.click(await screen.findByRole('tab', { name: /Reviews/ }))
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
  it('the level chip opens the rating; my level wins and the AI level stays visible', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const row = await screen.findByRole('row', { name: 'Rate shopping by zone' })
    const chip = within(row).getByRole('button', { name: /Complexity of .*: Medium$/ })
    await user.click(chip)

    const popover = screen.getByRole('dialog', { name: 'Complexity of Rate shopping by zone' })
    expect(within(popover).getByText('Two layers of one service, 33% tests')).toBeInTheDocument()
    expect(within(popover).getByText('Sonnet · rated Nov 11 · $0.03')).toBeInTheDocument()
    expect(within(popover).getByRole('button', { name: 'Clear my level' })).toBeDisabled()

    await user.click(within(popover).getByRole('button', { name: 'Low' }))
    const put = calls.find((c) => c.method === 'PUT')
    expect(put?.path).toBe('/api/v1/impact/deliveries/d1/level')
    expect(put?.body).toEqual({ level: 'low', version: 3 })
    expect(await within(popover).findByText('rated by me (AI said Medium)')).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: /Low, rated by me$/ })).toHaveTextContent(
      'Low· me',
    )
    expect(within(popover).getByRole('button', { name: 'Low' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )

    await user.click(within(popover).getByRole('button', { name: 'Clear my level' }))
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'PUT').at(-1)?.body).toEqual({
        level: null,
        version: 4,
      }),
    )
  })

  it('Re-rate starts a run; the info button shows what the levels mean; Esc closes', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/impact')
    const row = await screen.findByRole('row', { name: 'Rate shopping by zone' })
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
      calls.some((c) => c.method === 'POST' && c.path === '/api/v1/impact/deliveries/d1:rate'),
    ).toBe(true)
  })

  it('unrated items show Rate, failed ones say why, running ones say Rating…', async () => {
    const user = userEvent.setup()
    delivery = { ...baseDelivery, rating: unrated({ state: 'failed', error: 'the run timed out' }) }
    renderShell([featureModule], '/impact')
    const prRow = await screen.findByRole('row', { name: 'Rate shopping by zone' })
    expect(
      within(prRow).getByRole('button', { name: 'Rate Rate shopping by zone' }),
    ).toHaveAttribute('title', 'The rating failed: the run timed out')

    await user.click(screen.getByRole('tab', { name: /Tickets/ }))
    const row = await screen.findByRole('row', { name: 'ATP-9000 Royal Mail webhooks' })
    await user.click(within(row).getByRole('button', { name: 'Rate ATP-9000 Royal Mail webhooks' }))
    expect(
      calls.some((c) => c.method === 'POST' && c.path === '/api/v1/impact/deliveries/j1:rate'),
    ).toBe(true)
    expect(await within(row).findByText('Rating…')).toBeInTheDocument()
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
