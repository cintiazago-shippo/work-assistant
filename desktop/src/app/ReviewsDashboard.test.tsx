/** The dashboard with the Reviews module (F1, S5.2): Review queue widget, waiting items and
 * *Review next PR*. */
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeReviews, json, review } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule as agents } from '@/modules/agents'
import { featureModule as dashboard } from '@/modules/dashboard'
import { featureModule as reviews } from '@/modules/reviews'

let backend: ReturnType<typeof fakeReviews>
const opened: string[] = []

function setup(items: ReturnType<typeof review>[]) {
  backend = fakeReviews(items)
  vi.stubGlobal('fetch', async (request: Request) => {
    const own = await backend.fetch(request)
    if (own) return own
    const path = new URL(request.url).pathname
    if (path === '/api/v1/activity') return json({ items: [] })
    if (path === '/api/v1/agents/runs') return json({ items: [], next_cursor: null })
    if (path === '/api/v1/agents/summary') {
      return json({
        waiting_approvals: 0,
        active_runs: 0,
        queued_runs: 0,
        cost_today_usd: 0,
        daily_budget_usd: 80,
      })
    }
    return json({ detail: 'not here' }, 404)
  })
}

beforeEach(() => {
  opened.length = 0
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.spyOn(window, 'open').mockImplementation((url) => {
    opened.push(String(url))
    return null
  })
  setup(
    Array.from({ length: 6 }, (_, n) =>
      review(n + 1, `PR number ${n + 1}`, { score: 90 - n, waiting_hours: 30 - n }),
    ),
  )
})

afterEach(() => vi.unstubAllGlobals())

it('the Review queue widget shows the top 5, then +N more', async () => {
  renderShell([dashboard, reviews], '/dashboard')
  const widget = await screen.findByRole('list', { name: 'Review queue' })
  const links = within(widget).getAllByRole('link')
  expect(links.map((l) => l.textContent)).toEqual([
    expect.stringContaining('PR number 1'),
    expect.stringContaining('PR number 2'),
    expect.stringContaining('PR number 3'),
    expect.stringContaining('PR number 4'),
    expect.stringContaining('PR number 5'),
  ])
  expect(links[0]).toHaveAttribute('href', 'https://github.com/goshippo/webhooks/pull/1')
  expect(within(widget).getByText('+1 more')).toBeInTheDocument()
})

it('DSH-FR-02, S5.2-D3: the top 3 review requests wait for me, then +N more', async () => {
  renderShell([dashboard, reviews, agents], '/dashboard')
  const waiting = await screen.findByRole('list', { name: 'Waiting for you' })
  const first = await within(waiting).findByRole('link', { name: /Review · PR number 1/ })
  expect(first).toHaveTextContent('waiting 30 h')
  expect(within(waiting).queryByRole('link', { name: /Review · PR number 4/ })).toBeNull()
  expect(within(waiting).getByRole('link', { name: '+3 more reviews' })).toHaveAttribute(
    'href',
    '/reviews',
  )
})

it('DSH-FR-03, S5.2-D1: Review next PR (no shortcut) opens the top PR', async () => {
  renderShell([dashboard, reviews], '/dashboard')
  const next = await screen.findByRole('button', { name: 'Review next PR' })
  await vi.waitFor(() => expect(next).toBeEnabled())
  await userEvent.click(next)
  expect(opened).toEqual(['https://github.com/goshippo/webhooks/pull/1'])
})

it('with nothing waiting, the widget says so and Review next PR is off', async () => {
  setup([])
  renderShell([dashboard, reviews], '/dashboard')
  expect(await screen.findByText('Nothing waiting on your review.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Review next PR' })).toBeDisabled()
})
