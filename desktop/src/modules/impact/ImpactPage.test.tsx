import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import type { Delivery, ImportStatus, JiraTicket, Numbers, ReviewDone } from './api'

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

const delivery: Delivery = {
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
}

const ticket: JiraTicket = {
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
let calls: { method: string; path: string; search: string }[] = []

beforeEach(() => {
  calls = []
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
  }
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    calls.push({ method: request.method, path: url.pathname, search: url.search })
    switch (url.pathname) {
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
