import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { Day, History } from './days'
import { localToday, shiftDay } from './format'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const TODAY = localToday()

function makeDay(extra: Partial<Day> = {}): Day {
  return {
    date: TODAY,
    start: `${TODAY}T07:00:00Z`,
    end: `${shiftDay(TODAY, 1)}T07:00:00Z`,
    status: 'open',
    planned_at: `${TODAY}T07:00:00Z`,
    planned: [],
    version: 1,
    went_well: '',
    blockers: '',
    energy: null,
    top3: [],
    choices: {},
    tomorrow: shiftDay(TODAY, 1),
    closed_at: null,
    reopened_at: null,
    can_reopen: false,
    applied: null,
    after_close: null,
    facts: [
      {
        id: 'overplanned',
        kind: 'overplanned',
        text: 'Planned 9, finished 6.',
        chips: ['planned 9 · done 6'],
      },
    ],
    suggestions: [
      {
        id: 's1',
        title: 'Plan at most 6 todos tomorrow',
        why: 'You planned 9 and finished 6.',
        fact_ids: ['overplanned'],
        action: {
          kind: 'goal',
          title: 'Plan at most 6 todos',
          priority: 'medium',
          period: 'day',
          target: null,
        },
        state: 'open',
        made: null,
      },
      {
        id: 's2',
        title: 'Review #418 first thing',
        why: 'It has waited 26 h.',
        fact_ids: ['overplanned'],
        action: {
          kind: 'todo',
          title: 'Review #418',
          priority: 'high',
          period: 'day',
          target: null,
        },
        state: 'open',
        made: null,
      },
    ],
    coach: { status: 'done', source: 'ai', runs: 1, cost_usd: 0.04, note: null },
    coach_runs_left: 2,
    summary: {
      stats: {
        todos_done_of_planned: 6,
        todos_planned: 9,
        todos_added: 2,
        goals_hit: 2,
        goals_total: 3,
        prs_merged: 2,
        prs_opened: 1,
        reviews: 3,
        agent_runs: 5,
        agent_cost_usd: 4.1,
        agent_failed: 1,
      },
      todos: {
        planned: 9,
        done_of_planned: 6,
        added: [],
        added_done: 0,
        done_total: 6,
        unfinished: [
          { id: 't1', title: 'Reply to Ana', priority: 'medium', done: false },
          { id: 't2', title: 'Review PR 418', priority: 'high', done: false },
        ],
      },
      goals: { day: [], achieved_longer: [] },
      tasks: [],
      agents: { runs: 5, cost_usd: 4.1, failed: [] },
      github: {
        status: 'ok',
        reason: null,
        checked_at: `${TODAY}T18:00:00Z`,
        merged: [
          {
            repo: 'goshippo/rateService',
            number: 87,
            title: 'Expose warm-up',
            url: 'https://github.com/goshippo/rateService/pull/87',
            at: `${TODAY}T15:00:00Z`,
          },
        ],
        opened: [],
        reviews: [],
      },
    },
    ...extra,
  }
}

let day: Day
let history: History
let calls: { method: string; path: string; body?: unknown; ifMatch: string | null }[] = []

beforeEach(() => {
  day = makeDay()
  history = {
    month: `${TODAY.slice(0, 7)}-01`,
    rows: [
      {
        date: TODAY,
        status: 'closed',
        todos_done_of_planned: 6,
        todos_planned: 9,
        todos_added: 2,
        prs_merged: 2,
        reviews: 3,
        energy: 4,
        went_well: 'The planner got it right',
        after_close: 1,
        suggestions_added: 1,
        suggestions_shown: 4,
      },
    ],
    days_closed: 1,
    days_skipped: 0,
    planned_done_pct: 67,
    energy_avg: 4,
  }
  calls = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const path = decodeURIComponent(url.pathname)
    const text = await request.text()
    const body = text ? (JSON.parse(text) as Record<string, unknown>) : undefined
    calls.push({ method: request.method, path, body, ifMatch: request.headers.get('if-match') })
    if (path === '/api/v1/performance/days' && request.method === 'GET') return json(history)
    if (path.endsWith(':close')) {
      day = {
        ...day,
        status: 'closed',
        closed_at: `${TODAY}T21:42:00Z`,
        can_reopen: true,
        applied: { moved_tomorrow: 1, rescheduled: 0, dropped: 1, skipped: 0, top3_created: 0 },
      }
      return json(day)
    }
    if (path.endsWith(':reopen')) {
      day = { ...day, status: 'open', can_reopen: false }
      return json(day)
    }
    if (path.endsWith(':add') || path.endsWith(':dismiss')) {
      const id = path.split('/')[7]?.split(':')[0]
      const added = path.endsWith(':add')
      day = {
        ...day,
        suggestions: day.suggestions.map((x) =>
          x.id === id
            ? {
                ...x,
                state: added ? 'added' : 'dismissed',
                made: added ? 'Day goal for Thursday' : null,
              }
            : x,
        ),
      }
      return json(day)
    }
    if (path.endsWith('coach:run')) {
      day = { ...day, coach: { ...day.coach, status: 'running', runs: 2 }, coach_runs_left: 1 }
      return json(day)
    }
    if (path.includes('/choice')) {
      const id = path.split('/')[7] ?? ''
      day = { ...day, choices: { ...day.choices, [id]: body as Day['choices'][string] } }
      return json(day)
    }
    if (request.method === 'PATCH') {
      day = { ...day, ...(body as Partial<Day>), version: day.version + 1 }
      return json(day)
    }
    if (path.startsWith('/api/v1/performance/days/')) return json(day)
    if (path === '/api/v1/performance/goals') {
      const period = { kind: 'day', start: TODAY, end: TODAY }
      return json({ day: period, week: period, month: period, goals: [] })
    }
    if (path === '/api/v1/health') return json({ status: 'ok', version: 't', database: 'ok' })
    return json({ items: [] })
  })
})

describe('Daily review (S4.2)', () => {
  it('opens from ⌘⇧E with the Performance tabs', async () => {
    renderShell([featureModule], '/performance')
    await screen.findByRole('tab', { name: 'Goals', selected: true })
    fireEvent.keyDown(window, { key: 'E', metaKey: true, ctrlKey: true, shiftKey: true })
    expect(await screen.findByRole('tab', { name: 'Daily review', selected: true })).toBeVisible()
    expect(screen.getByRole('tab', { name: 'Goals' })).toBeVisible()
    expect(await screen.findByText('6 of 9')).toBeVisible()
    expect(screen.getByRole('link', { name: 'rateService #87' })).toHaveAttribute(
      'href',
      'https://github.com/goshippo/rateService/pull/87',
    )
  })

  it('stores a choice for an unfinished todo', async () => {
    renderShell([featureModule], '/performance/review')
    const group = await screen.findByRole('radiogroup', { name: /Reply to Ana/ })
    expect(within(group).getByRole('radio', { name: 'Move to tomorrow' })).toBeChecked()
    await userEvent.click(within(group).getByRole('radio', { name: 'Drop' }))
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: 'PUT',
          path: '/api/v1/performance/days/today/todos/t1/choice',
          body: { kind: 'drop', due: null },
        }),
      ),
    )
    expect(await screen.findByText(/1 todo move to tomorrow · 1 dropped/)).toBeVisible()
  })

  it('saves reflections and energy as I type', async () => {
    renderShell([featureModule], '/performance/review')
    await userEvent.type(await screen.findByLabelText('What went well'), 'Good day')
    await userEvent.click(screen.getByRole('button', { name: '4' }))
    await waitFor(
      () =>
        expect(calls).toContainEqual(
          expect.objectContaining({
            method: 'PATCH',
            body: { went_well: 'Good day', energy: 4 },
            ifMatch: '1',
          }),
        ),
      { timeout: 3000 },
    )
    expect(await screen.findByText('Saved')).toBeVisible()
  })

  it('asks before closing with undecided todos, then shows what it did', async () => {
    renderShell([featureModule], '/performance/review')
    await userEvent.click(await screen.findByRole('button', { name: /Close the day/ }))
    const dialog = await screen.findByRole('dialog', { name: 'Close the day?' })
    expect(within(dialog).getByText(/2 unfinished todos will move to tomorrow/)).toBeVisible()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close the day' }))
    expect(await screen.findByText(/Closed at/)).toBeVisible()
    expect(screen.getByText(/Closing moved 1 to tomorrow, rescheduled 0, dropped 1/)).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Reopen the day' }))
    expect(await screen.findByText(/Open · the day ends at/)).toBeVisible()
  })

  it('adds to tomorrow’s top 3 from my todos or as new', async () => {
    renderShell([featureModule], '/performance/review')
    const input = await screen.findByLabelText('Add to tomorrow’s top 3')
    await userEvent.type(input, 'Reply to Ana{Enter}')
    await userEvent.type(input, 'Write the plan review{Enter}')
    const top = screen.getByRole('region', { name: "Tomorrow's top 3" })
    expect(within(top).getByText('Write the plan review')).toBeVisible()
    await waitFor(
      () =>
        expect(calls).toContainEqual(
          expect.objectContaining({
            method: 'PATCH',
            body: {
              top3: [
                { title: 'Reply to Ana', todo_id: 't1' },
                { title: 'Write the plan review', todo_id: null },
              ],
            },
          }),
        ),
      { timeout: 3000 },
    )
  })
})

describe('Day coach (S4.3)', () => {
  it('shows suggestions with their facts; Add and Dismiss', async () => {
    renderShell([featureModule], '/performance/review')
    const coach = await screen.findByRole('region', { name: 'Day coach' })
    expect(within(coach).getByText(/AI · \$0.04 of \$0.20 today/)).toBeVisible()
    const plan = within(coach).getByRole('article', { name: 'Plan at most 6 todos tomorrow' })
    expect(within(plan).getByText('planned 9 · done 6')).toBeVisible()
    await userEvent.click(within(plan).getByRole('button', { name: 'Add day goal' }))
    expect(await within(coach).findByText('Day goal for Thursday')).toBeVisible()
    const review = within(coach).getByRole('article', { name: 'Review #418 first thing' })
    expect(within(review).getByRole('button', { name: 'Add todo for tomorrow' })).toBeVisible()
    await userEvent.click(within(review).getByRole('button', { name: 'Dismiss' }))
    await waitFor(() =>
      expect(within(coach).queryByRole('article', { name: 'Review #418 first thing' })).toBeNull(),
    )
    expect(calls.map((c) => c.path)).toContain('/api/v1/performance/days/today/suggestions/s1:add')
  })

  it('regenerates and shows that it is writing', async () => {
    renderShell([featureModule], '/performance/review')
    const coach = await screen.findByRole('region', { name: 'Day coach' })
    await userEvent.click(within(coach).getByRole('button', { name: 'Regenerate (2 left)' }))
    expect(await within(coach).findByText('Writing suggestions…')).toBeVisible()
    expect(within(coach).getByRole('button', { name: /Regenerate/ })).toBeDisabled()
  })
})

describe('History (S4.2)', () => {
  it('lists the month with its totals', async () => {
    renderShell([featureModule], '/performance/history')
    expect(await screen.findByText('The planner got it right')).toBeVisible()
    expect(screen.getByText('67%')).toBeVisible()
    expect(screen.getByText('+1 after closing')).toBeVisible()
    expect(screen.getByText('1 of 4 added')).toBeVisible()
    expect(screen.getByText('Closed')).toBeVisible()
  })
})
