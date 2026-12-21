import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { aiReview, fakeReviews, json, review } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule } from '.'

let backend: ReturnType<typeof fakeReviews>
const opened: string[] = []

function setup(...args: Parameters<typeof fakeReviews>) {
  backend = fakeReviews(...args)
  vi.stubGlobal(
    'fetch',
    async (request: Request) => (await backend.fetch(request)) ?? json({ detail: 'not here' }, 404),
  )
}

beforeEach(() => {
  opened.length = 0
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.spyOn(window, 'open').mockImplementation((url) => {
    opened.push(String(url))
    return null
  })
  setup(
    [
      review(418, 'Webhook signature v2', { score: 92 }),
      review(7, 'Refunds: idempotency key', {
        repo: 'billing',
        to_me: false,
        teams: ['goshippo/payments'],
        labels: ['urgent'],
        ci: 'failing',
        score: 70,
      }),
      review(9, 'Batch purchase: stream results', { score: 40, waiting_hours: 60 }),
    ],
    [review(3, 'WIP: carrier toggle cleanup', { draft: true, score: 20 })],
  )
})

const table = () => screen.findByRole('table', { name: 'Waiting on your review' })
const rowTitles = async () =>
  within(await table())
    .getAllByRole('row')
    .slice(1)
    .map((r) => r.getAttribute('aria-label'))

describe('Reviews page (S5.2)', () => {
  it('REV-FR-01, 02: the queue in score order with who asked, size, waiting and CI', async () => {
    renderShell([featureModule], '/reviews')
    expect(await rowTitles()).toEqual([
      'Webhook signature v2',
      'Refunds: idempotency key',
      'Batch purchase: stream results',
    ])
    const refunds = within(await table()).getByRole('row', { name: 'Refunds: idempotency key' })
    expect(refunds).toHaveTextContent('@goshippo/payments')
    expect(refunds).toHaveTextContent('urgent')
    expect(refunds).toHaveTextContent('Failing')
    const batch = within(await table()).getByRole('row', { name: /Batch purchase/ })
    expect(batch).toHaveTextContent('3 d')
    expect(batch).toHaveTextContent('+412 / \u221288')
    expect(screen.getByRole('table', { name: 'Draft PRs' })).toHaveTextContent('WIP: carrier')
    expect(screen.getByText(/Synced from GitHub 3 min ago/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Webhook signature v2' })).toHaveAttribute(
      'href',
      'https://github.com/goshippo/webhooks/pull/418',
    )
  })

  it('the score explains itself on focus', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    const score = await screen.findByRole('button', { name: '92' })
    await user.click(score)
    expect(score).toHaveAccessibleDescription(/Score 92.*Waiting 26 h.*\+26.*Requested from you/)
    const tip = document.getElementById(score.getAttribute('aria-describedby') ?? '')
    expect(tip).not.toHaveClass('sr-only')
    await user.tab()
    expect(tip).toHaveClass('sr-only')
  })

  it('tabs filter Me and My teams', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    await table()
    await user.click(screen.getByRole('tab', { name: /My teams/ }))
    expect(await rowTitles()).toEqual(['Refunds: idempotency key'])
    await user.click(screen.getByRole('tab', { name: /^Me/ }))
    expect(await rowTitles()).toEqual(['Webhook signature v2', 'Batch purchase: stream results'])
  })

  it('snooze presets send the right choice and the snoozed list can unsnooze', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    await user.click(await screen.findByRole('button', { name: 'Snooze Webhook signature v2' }))
    await user.click(screen.getByRole('menuitem', { name: 'Until tomorrow' }))
    await waitFor(async () => expect(await rowTitles()).not.toContain('Webhook signature v2'))
    expect(backend.state.calls.find((c) => c.path.endsWith(':snooze'))?.body).toEqual({
      until_tomorrow: true,
      until_new_commits: false,
    })

    await user.click(screen.getByRole('button', { name: 'Snoozed · 1' }))
    const list = await screen.findByRole('list', { name: 'Snoozed reviews' })
    expect(list).toHaveTextContent('until new commits')
    await user.click(within(list).getByRole('button', { name: 'Unsnooze' }))
    await waitFor(async () => expect(await rowTitles()).toContain('Webhook signature v2'))

    await user.click(screen.getByRole('button', { name: 'Snooze Refunds: idempotency key' }))
    await user.click(screen.getByRole('menuitem', { name: 'For 1 hour' }))
    const snoozes = () => backend.state.calls.filter((c) => c.path.endsWith(':snooze'))
    await waitFor(() => expect(snoozes()).toHaveLength(2))
    const hour = snoozes()[1]?.body as { until: string }
    expect(new Date(hour.until).getTime() - Date.now()).toBeGreaterThan(59 * 60_000)
  })

  it('keys: j/k move, ⌥↑ reorders, Enter opens, s snoozes; back to score order', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    const first = within(await table()).getByRole('row', { name: 'Webhook signature v2' })
    first.focus()
    await user.keyboard('j')
    expect(within(await table()).getByRole('row', { name: /Refunds/ })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(opened).toEqual(['https://github.com/goshippo/webhooks/pull/7'])

    await user.keyboard('j{Alt>}{ArrowUp}{/Alt}')
    await waitFor(async () =>
      expect(await rowTitles()).toEqual([
        'Webhook signature v2',
        'Batch purchase: stream results',
        'Refunds: idempotency key',
      ]),
    )
    expect(backend.state.calls.find((c) => c.path.endsWith(':move'))?.body).toEqual({
      before_id: 'r7',
    })

    await user.click(
      screen.getByRole('button', { name: 'Back to score order: Batch purchase: stream results' }),
    )
    await waitFor(async () => expect((await rowTitles())[2]).toBe('Batch purchase: stream results'))

    within(await table())
      .getByRole('row', { name: 'Webhook signature v2' })
      .focus()
    await user.keyboard('s')
    expect(screen.getByRole('menu', { name: 'Snooze Webhook signature v2' })).toBeInTheDocument()
  })

  it('Review next PR opens the top one, and is off when nothing waits', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    await table()
    await user.click(screen.getByRole('button', { name: 'Review next PR' }))
    expect(opened).toEqual(['https://github.com/goshippo/webhooks/pull/418'])
  })

  it('empty queue', async () => {
    setup([])
    renderShell([featureModule], '/reviews')
    expect(await screen.findByText('Nothing is waiting on your review.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Review next PR' })).toBeDisabled()
  })

  it('signed out: the reason, the last queue and a way to Settings', async () => {
    setup([review(1, 'Older PR')])
    backend.state.sync.error = 'GitHub CLI is not logged in: run `gh auth login`'
    renderShell([featureModule], '/reviews')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('gh auth login')
    expect(alert).toHaveTextContent('Showing the queue from the last sync.')
    expect(within(alert).getByRole('link', { name: 'Open Settings' })).toHaveAttribute(
      'href',
      '/settings',
    )
    expect(await rowTitles()).toEqual(['Older PR'])
  })

  it('rate limited: when it resets', async () => {
    backend.state.sync.error = 'GitHub is rate limiting'
    backend.state.sync.reset_at = '2026-12-18T18:42:00Z'
    renderShell([featureModule], '/reviews')
    expect(await screen.findByRole('alert')).toHaveTextContent('GitHub is rate limiting until')
  })

  it('Refresh syncs now', async () => {
    const user = userEvent.setup()
    backend.state.synced_at = new Date(Date.now() - 2 * 3600_000).toISOString()
    renderShell([featureModule], '/reviews')
    expect(await screen.findByText(/Synced from GitHub 2 h ago/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(await screen.findByText(/Synced from GitHub just now/)).toBeInTheDocument()
  })
})

describe('AI review (S5.3)', () => {
  const panel = () => screen.findByRole('region', { name: 'AI review of Webhook signature v2' })

  it('REV-FR-03: AI review starts it; the panel shows the live log, then the result', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    await user.click(await screen.findByRole('button', { name: 'AI review Webhook signature v2' }))

    expect(backend.state.calls.some((c) => c.path === '/api/v1/reviews/r418/ai-review')).toBe(true)
    const running = await panel()
    expect(running).toHaveTextContent('Reviewing…')
    expect(await within(running).findByRole('list', { name: 'Live log' })).toHaveTextContent(
      '› Read webhooks/signing.py',
    )
    expect(within(running).getByRole('link', { name: 'Open the run' })).toHaveAttribute(
      'href',
      '/agents?run=run-1',
    )
    const row = within(await table()).getByRole('row', { name: 'Webhook signature v2' })
    expect(await within(row).findByRole('button', { name: /Running…/ })).toBeInTheDocument()
  })

  it('a finished review: findings by file, file notes, risk and cost', async () => {
    setup([
      review(418, 'Webhook signature v2', {
        ai: {
          id: 'ai1',
          state: 'done',
          run_id: 'run-1',
          findings: 2,
          risk: 'medium',
          cost_usd: 0.84,
          model: 'opus',
          stale: false,
          error: null,
          open_findings: 2,
        },
      }),
    ])
    backend.state.ai['r418'] = aiReview()
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    const cell = await screen.findByRole('button', { name: /2 findings · risk medium/ })
    expect(cell).toHaveTextContent('Opus · $0.84')
    await user.click(cell)

    const result = await panel()
    expect(await within(result).findByText('Risk: medium')).toBeInTheDocument()
    expect(result).toHaveTextContent('Verifies both signature headers.')
    expect(result).toHaveTextContent('read the code in a read-only checkout')
    const file = within(result).getByRole('region', { name: 'webhooks/signing.py' })
    expect(file).toHaveTextContent('major · security')
    expect(file).toHaveTextContent('line 46')
    expect(file).toHaveTextContent('Suggested comment: “Could we use hmac.compare_digest here?”')
    expect(file).toHaveTextContent("file note · line 90 isn't in the diff")
    await user.click(within(result).getByRole('button', { name: 'Close the AI review' }))
    expect(screen.queryByRole('region', { name: /AI review of/ })).toBeNull()
  })

  it('stale and failed reviews offer to run again', async () => {
    const summary = {
      id: 'ai1',
      run_id: 'run-1',
      findings: 0,
      risk: null,
      cost_usd: 0.4,
      model: 'opus',
      error: null,
      open_findings: 0,
    }
    setup([
      review(418, 'Webhook signature v2', { ai: { ...summary, state: 'done', stale: true } }),
      review(7, 'Refunds', {
        ai: { ...summary, state: 'failed', stale: false, error: 'the run hit its $2 limit' },
      }),
    ])
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    const stale = within(await table()).getByRole('row', { name: 'Webhook signature v2' })
    expect(stale).toHaveTextContent('For an older commit')
    await user.click(within(stale).getByRole('button', { name: 'Run again' }))
    expect(backend.state.calls.some((c) => c.path === '/api/v1/reviews/r418/ai-review')).toBe(true)
    const failed = within(await table()).getByRole('row', { name: 'Refunds' })
    expect(within(failed).getByRole('button', { name: 'Failed' })).toHaveAttribute(
      'title',
      'the run hit its $2 limit',
    )
    expect(within(failed).getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('diff only: the panel says why', async () => {
    setup([
      review(418, 'Webhook signature v2', {
        ai: {
          id: 'ai1',
          state: 'done',
          run_id: 'run-1',
          findings: 2,
          risk: 'medium',
          cost_usd: 0.84,
          model: 'opus',
          stale: false,
          error: null,
          open_findings: 2,
        },
      }),
    ])
    backend.state.ai['r418'] = aiReview({
      checkout: false,
      checkout_note: 'no clone of goshippo/webhooks under ~/dev/projects',
    })
    const user = userEvent.setup()
    renderShell([featureModule], '/reviews')
    await user.click(await screen.findByRole('button', { name: /2 findings/ }))
    expect(await panel()).toHaveTextContent(
      'diff only (no clone of goshippo/webhooks under ~/dev/projects)',
    )
  })
})
