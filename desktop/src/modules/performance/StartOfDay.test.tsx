import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { localToday, shiftDay } from './format'
import { planLimit, type StartPanel, useStartOfDay } from './start'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const TODAY = localToday()
const YESTERDAY = shiftDay(TODAY, -1)

function makePanel(extra: Partial<StartPanel> = {}): StartPanel {
  return {
    date: TODAY,
    due: true,
    started_at: null,
    next_boundary: `${shiftDay(TODAY, 1)}T07:00:00Z`,
    unclosed: null,
    yesterday: {
      date: YESTERDAY,
      closed_at: `${YESTERDAY}T21:42:00Z`,
      energy: 4,
      top3: [
        { title: 'Review PR #418', todo_id: 't1', done: false },
        { title: 'Write the plan review', todo_id: 't2', done: true },
      ],
      added: [{ title: 'Plan at most 2 todos', made: 'Day goal for today' }],
    },
    overdue: [
      { id: 'o1', title: 'Reply to Ana', priority: 'high', due_date: YESTERDAY, ticked: true },
      {
        id: 'o2',
        title: 'Update the runbook',
        priority: 'none',
        due_date: '2026-12-01',
        ticked: false,
      },
    ],
    today_count: 2,
    goals: [
      { id: 'g1', title: 'Plan at most 2 todos', kind: 'checkbox', target: null },
      { id: 'g2', title: 'Ship it', kind: 'checkbox', target: null },
    ],
    plan_limit: 2,
    top3_today: ['Review PR #418'],
    sources: { top3: 1, carried: 0, suggestions: 0, due_today: 1 },
    reminder_asked: true,
    ...extra,
  }
}

const STATS = {
  todos_done_of_planned: 6,
  todos_planned: 9,
  todos_added: 1,
  prs_merged: 2,
  prs_opened: 1,
  reviews: 3,
  agent_runs: 5,
  agent_failed: 0,
  agent_cost_usd: 0.4,
  goals_hit: 1,
  goals_total: 2,
}

let panel: StartPanel
let calls: { method: string; path: string; body?: unknown }[] = []

beforeEach(() => {
  panel = makePanel()
  calls = []
  useStartOfDay.setState({ open: false, waitingOn: null })
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = decodeURIComponent(new URL(request.url).pathname)
    const text = await request.text()
    const body = text ? (JSON.parse(text) as Record<string, unknown>) : undefined
    calls.push({ method: request.method, path, body })
    if (path === '/api/v1/performance/start') {
      if (request.method === 'POST')
        panel = { ...panel, due: false, started_at: `${TODAY}T12:00:00Z` }
      return json(panel)
    }
    if (path === '/api/v1/performance/start:skip') {
      panel = { ...panel, due: false }
      return json(panel)
    }
    if (path.endsWith(':skip')) {
      panel = { ...panel, unclosed: null }
      return new Response(null, { status: 204 })
    }
    return json({ detail: 'not here' }, 404)
  })
})

describe('Start of day (DSH-FR-07)', () => {
  it('shows on launch with yesterday, overdue ticked from yesterday and goals', async () => {
    renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('heading', { level: 2 })).toBeInTheDocument()
    expect(within(dialog).getByText(/energy 4/)).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Start the day' })).toHaveFocus()
    expect(within(dialog).getByText('Review PR #418')).toBeInTheDocument()
    expect(within(dialog).getByText('Write the plan review')).toHaveClass('line-through')
    expect(within(dialog).getByRole('checkbox', { name: /Reply to Ana/ })).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: /Update the runbook/ })).not.toBeChecked()
    // 2 today + 1 ticked overdue = 3, over "Plan at most 2 todos"
    expect(within(dialog).getByText(/3 planned, and your goal says at most 2/)).toBeInTheDocument()
    expect(
      within(dialog).getByText('1 from your top 3 · 1 moved from yesterday · 1 due today'),
    ).toBeInTheDocument()
  })

  it('starts the day with the ticked todos and goal changes', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('checkbox', { name: /Ship it/ }))
    await user.click(within(dialog).getByRole('button', { name: '+ Add a goal' }))
    await user.type(
      within(dialog).getByRole('textbox', { name: 'New goal for today' }),
      'Review PRs',
    )
    await user.type(within(dialog).getByRole('textbox', { name: 'Target (optional)' }), '3')
    await user.click(within(dialog).getByRole('button', { name: 'Add' }))
    expect(
      within(dialog).getByText('Moves 1 todo to today and confirms 2 goals'),
    ).toBeInTheDocument()

    await user.click(within(dialog).getByRole('button', { name: 'Start the day' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      move: ['o1'],
      remove_goals: ['g2'],
      add_goals: [{ title: 'Review PRs', target: 3 }],
      reminder: null,
    })
  })

  it('Esc skips for today', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/performance')
    await screen.findByRole('dialog')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(calls.some((c) => c.path === '/api/v1/performance/start:skip')).toBe(true)
  })

  it('offers an unclosed day first (M4-D8)', async () => {
    const user = userEvent.setup()
    panel = makePanel({
      unclosed: { date: YESTERDAY, stats: STATS },
    })
    renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    expect(
      within(dialog).getByText(/6 of 9 todos done · 2 PRs merged · 3 reviews/),
    ).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Skip it' }))
    expect(await within(dialog).findByRole('button', { name: 'Start the day' })).toBeInTheDocument()
    expect(calls.some((c) => c.path === `/api/v1/performance/days/${YESTERDAY}:skip`)).toBe(true)
  })

  it('Close it now opens that review and comes back after', async () => {
    const user = userEvent.setup()
    panel = makePanel({ unclosed: { date: YESTERDAY, stats: STATS } })
    const { router } = renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: /^Close .* now$/ }))
    await waitFor(() =>
      expect(router.state.location.pathname).toBe(`/performance/review/${YESTERDAY}`),
    )
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    panel = { ...panel, unclosed: null }
    await router.navigate('/performance')
    expect(await screen.findByRole('button', { name: 'Start the day' })).toBeInTheDocument()
  })

  it('stays closed when the day was already started', async () => {
    panel = makePanel({ due: false })
    renderShell([featureModule], '/performance')
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/v1/performance/start')).toBe(true),
    )
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('Reminder step (S4.5, M4-D16)', () => {
  it('asks once: the answer goes with Start the day', async () => {
    const user = userEvent.setup()
    panel = makePanel({ reminder_asked: false })
    renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    const step = within(dialog).getByRole('region', { name: 'Remind me to close the day' })
    expect(within(step).getByLabelText('Reminder time')).toHaveValue('18:00')
    expect(within(step).getByRole('button', { name: 'Saturday' })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    await user.click(within(step).getByRole('button', { name: 'Friday' })) // off
    expect(
      within(dialog).getByText(/reminds you at 18:00 on Mon, Tue, Wed, Thu/),
    ).toBeInTheDocument()

    await user.click(within(dialog).getByRole('button', { name: 'Start the day' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      reminder: { enabled: true, at: '18:00', weekdays: [0, 1, 2, 3] },
    })
  })

  it('No reminder is an answer too; no step once answered', async () => {
    const user = userEvent.setup()
    panel = makePanel({ reminder_asked: false })
    renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('checkbox', { name: 'No reminder' }))
    expect(within(dialog).getByLabelText('Reminder time')).toBeDisabled()
    await user.click(within(dialog).getByRole('button', { name: 'Start the day' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      reminder: { enabled: false },
    })
  })

  it('is not shown once answered', async () => {
    renderShell([featureModule], '/performance')
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).queryByRole('region', { name: 'Remind me to close the day' })).toBeNull()
  })
})

describe('planLimit', () => {
  it('reads "Plan at most N todos"', () => {
    expect(planLimit(['Ship it', 'Plan at most 6 todos', 'plan at most 4'])).toBe(4)
    expect(planLimit(['Ship it'])).toBeNull()
  })
})
