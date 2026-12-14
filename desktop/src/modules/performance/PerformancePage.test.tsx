import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { Goal } from './api'
import { localToday, shiftDay } from './format'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const TODAY = localToday()
const DAY = { kind: 'day' as const, start: TODAY, end: TODAY }
const WEEK = { kind: 'week' as const, start: shiftDay(TODAY, -1), end: shiftDay(TODAY, 5) }
const MONTH = { kind: 'month' as const, start: TODAY.slice(0, 8) + '01', end: shiftDay(TODAY, 20) }
const PERIODS = { day: DAY, week: WEEK, month: MONTH }

function goal(id: string, title: string, extra: Partial<Goal> = {}): Goal {
  return {
    id,
    title,
    period: DAY,
    kind: 'counter',
    target: 3,
    progress: 0,
    achieved: false,
    parent_id: null,
    status: 'active',
    created_at: '2026-12-08T15:00:00Z',
    version: 1,
    ...extra,
  }
}

let goals: Goal[] = []
let calls: {
  method: string
  path: string
  query: string
  body?: unknown
  ifMatch: string | null
}[] = []

beforeEach(() => {
  goals = []
  calls = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const path = decodeURIComponent(url.pathname)
    const text = await request.text()
    const body = text ? (JSON.parse(text) as Record<string, unknown>) : undefined
    calls.push({
      method: request.method,
      path,
      query: url.search,
      body,
      ifMatch: request.headers.get('if-match'),
    })
    if (path === '/api/v1/performance/goals' && request.method === 'GET') {
      return json({ ...PERIODS, goals: goals.filter((g) => g.status === 'active') })
    }
    if (path === '/api/v1/performance/goals' && body) {
      const kind = body['kind'] as Goal['kind']
      const created = goal(String(goals.length + 1), String(body['title']), {
        kind,
        period: PERIODS[body['period'] as keyof typeof PERIODS],
        target: kind === 'checkbox' ? 1 : Number(body['target']),
        parent_id: (body['parent_id'] as string | null) ?? null,
      })
      goals.push(created)
      return json(created, 201)
    }
    const [, id, action] = /\/goals\/([^/:]+):?(\w+)?$/.exec(path) ?? []
    const item = goals.find((g) => g.id === id)
    if (!item) return json({ status: 404, code: 'NOT_FOUND', title: 'x', type: 'x' }, 404)
    if (request.method === 'DELETE') {
      item.status = 'archived'
      return new Response(null, { status: 204 })
    }
    if (action === 'restore') item.status = 'active'
    if (request.method === 'PATCH') Object.assign(item, body, { version: item.version + 1 })
    if (action === 'progress' && body) {
      item.progress = body['done'] !== undefined ? (body['done'] ? 1 : 0) : Number(body['progress'])
    }
    item.achieved = item.progress >= item.target
    return json(item)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

const column = (name: string) => screen.getByRole('region', { name: `${name} goals` })

describe('Goals', () => {
  it('PRF-FR-01: adds a day goal that counts closed todos', async () => {
    renderShell([featureModule], '/performance')
    expect(await screen.findByText(/Set what you want to achieve/)).toBeInTheDocument()

    await userEvent.click(within(column('Day')).getByRole('button', { name: 'Add day goal' }))
    await userEvent.type(screen.getByRole('textbox', { name: 'Goal' }), 'Close 2 todos')
    await userEvent.clear(screen.getByRole('spinbutton', { name: 'Target' }))
    await userEvent.type(screen.getByRole('spinbutton', { name: 'Target' }), '2')
    await userEvent.click(screen.getByRole('button', { name: 'Add goal' }))

    const card = await within(column('Day')).findByRole('article', { name: 'Close 2 todos' })
    expect(within(card).getByText('counted from your todos')).toBeInTheDocument()
    expect(within(card).getByText('0 / 2')).toBeInTheDocument()
    expect(calls).toContainEqual(
      expect.objectContaining({
        method: 'POST',
        body: {
          title: 'Close 2 todos',
          period: 'day',
          kind: 'todos_closed',
          target: 2,
          date: TODAY,
          parent_id: null,
        },
      }),
    )
  })

  it('PRF-FR-02: ticks a checkbox goal and counts a counter goal by hand', async () => {
    goals = [
      goal('1', 'Write the plan', { kind: 'checkbox', target: 1 }),
      goal('2', 'Merge 3 PRs', { period: WEEK, progress: 2 }),
    ]
    renderShell([featureModule], '/performance')

    await userEvent.click(await screen.findByRole('checkbox', { name: 'Tick Write the plan' }))
    expect(await screen.findByRole('checkbox', { name: 'Untick Write the plan' })).toBeChecked()

    await userEvent.click(screen.getByRole('button', { name: 'Increase Merge 3 PRs' }))
    const card = screen.getByRole('article', { name: 'Merge 3 PRs' })
    await waitFor(() => expect(within(card).getByText('3 / 3')).toBeInTheDocument())
    expect(within(card).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '3')
    expect(calls).toContainEqual(
      expect.objectContaining({
        path: '/api/v1/performance/goals/2:progress',
        body: { progress: 3 },
      }),
    )
  })

  it('PRF-FR-03: a day goal can be part of a week goal; both show the link', async () => {
    goals = [goal('w', 'Finish M1', { period: WEEK, kind: 'checkbox', target: 1 })]
    renderShell([featureModule], '/performance')
    await screen.findByRole('article', { name: 'Finish M1' })

    await userEvent.click(within(column('Day')).getByRole('button', { name: 'Add day goal' }))
    await userEvent.type(screen.getByRole('textbox', { name: 'Goal' }), 'Goals UI')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Kind' }), 'checkbox')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Part of' }), 'w')
    await userEvent.click(screen.getByRole('button', { name: 'Add goal' }))

    const child = await screen.findByRole('article', { name: 'Goals UI' })
    expect(within(child).getByText('Part of week goal “Finish M1”')).toBeInTheDocument()
    const parent = screen.getByRole('article', { name: 'Finish M1' })
    expect(within(parent).getByRole('list', { name: 'Goals in Finish M1' })).toHaveTextContent(
      'Goals UI',
    )
  })

  it('edits a goal with If-Match, archives it at once and Undo brings it back (S2.9)', async () => {
    goals = [goal('1', 'Read papers')]
    renderShell([featureModule], '/performance')

    await userEvent.click(await screen.findByRole('button', { name: 'Edit Read papers' }))
    const title = screen.getByRole('textbox', { name: 'Goal' })
    await userEvent.clear(title)
    await userEvent.type(title, 'Read 2 papers{Enter}')
    expect(await screen.findByRole('article', { name: 'Read 2 papers' })).toBeInTheDocument()
    expect(calls).toContainEqual(
      expect.objectContaining({ method: 'PATCH', body: { title: 'Read 2 papers' }, ifMatch: '1' }),
    )

    await userEvent.click(screen.getByRole('button', { name: 'Archive Read 2 papers' }))
    await waitFor(() =>
      expect(screen.queryByRole('article', { name: 'Read 2 papers' })).not.toBeInTheDocument(),
    )
    const toast = screen.getByRole('status')
    expect(toast).toHaveTextContent('Archived “Read 2 papers”')

    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }))
    expect(await screen.findByRole('article', { name: 'Read 2 papers' })).toBeInTheDocument()
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(
      expect.arrayContaining([
        'DELETE /api/v1/performance/goals/1',
        'POST /api/v1/performance/goals/1:restore',
      ]),
    )
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('moves between days', async () => {
    renderShell([featureModule], '/performance')
    await screen.findByRole('region', { name: 'Day goals' })

    await userEvent.click(screen.getByRole('button', { name: 'Previous day' }))

    await waitFor(() =>
      expect(calls.some((c) => c.query === `?date=${shiftDay(TODAY, -1)}`)).toBe(true),
    )
    expect(screen.getByRole('button', { name: 'Today' })).toBeEnabled()
  })
})
