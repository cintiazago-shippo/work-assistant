/** The dashboard with the Incidents module (S6.4, F1): the Incidents widget and *Investigation
 * ready* in Waiting for you. */
import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeIncidents, investigation } from '@/test/fakeIncidents'
import { json } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule as agents } from '@/modules/agents'
import { featureModule as dashboard } from '@/modules/dashboard'
import { featureModule as incidents } from '@/modules/incidents'

let backend: ReturnType<typeof fakeIncidents>

function setup(items: ReturnType<typeof investigation>[]) {
  backend = fakeIncidents(items)
  vi.stubGlobal('fetch', async (request: Request) => {
    const own = await backend.fetch(request)
    if (own) return own
    const path = new URL(request.url).pathname
    if (path === '/api/v1/activity') return json({ items: [] })
    if (path === '/api/v1/agents/runs') return json({ items: [], next_cursor: null })
    if (path === '/api/v1/agents/summary') {
      return json({ waiting_approvals: 0, active_runs: 0, queued_runs: 0, cost_today_usd: 0,
        daily_budget_usd: 80 }) // prettier-ignore
    }
    return json({ detail: 'not here' }, 404)
  })
}

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})

afterEach(() => vi.unstubAllGlobals())

it('the Incidents widget lists open ones by severity, then most recently changed', async () => {
  setup([
    investigation(1, { title: 'Old SEV3', severity: 'SEV3', updated_at: '2026-12-20T10:00:00Z' }),
    investigation(2, { title: 'SEV1 now', severity: 'SEV1', status: 'investigating' }),
    investigation(3, { title: 'New SEV3', severity: 'SEV3', updated_at: '2026-12-22T10:00:00Z' }),
    investigation(4, { title: 'Done', status: 'resolved' }),
  ])
  renderShell([dashboard, incidents], '/dashboard')
  const list = await screen.findByRole('list', { name: 'Open investigations' })
  expect(
    within(list)
      .getAllByRole('link')
      .map((l) => l.textContent),
  ).toEqual([
    expect.stringContaining('SEV1 now'),
    expect.stringContaining('New SEV3'),
    expect.stringContaining('Old SEV3'),
  ])
  expect(screen.getByText('3 open')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'All investigations' })).toHaveAttribute(
    'href',
    '/incidents',
  )
})

it('the widget says when nothing is open', async () => {
  setup([investigation(1, { status: 'closed' })])
  renderShell([dashboard, incidents], '/dashboard')
  expect(await screen.findByText('No open investigations.')).toBeInTheDocument()
})

it('F1: Investigation ready waits for me', async () => {
  setup([])
  backend.state.waiting = [
    { id: 'i7', number: 7, title: 'Labels slow', severity: 'SEV2', hypotheses: 2,
      finished_at: '2026-12-22T15:00:00Z' }, // prettier-ignore
  ]
  renderShell([dashboard, incidents, agents], '/dashboard')
  const waiting = await screen.findByRole('list', { name: 'Waiting for you' })
  const item = await within(waiting).findByRole('link', { name: /Investigation ready/ })
  expect(item).toHaveTextContent('Labels slow · 2 hypotheses to review')
  expect(item).toHaveAttribute('href', '/incidents/i7')
})
