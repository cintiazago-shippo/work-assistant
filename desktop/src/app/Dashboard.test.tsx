/** The dashboard composed with the real Todos and Performance modules (F1). */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Star } from 'lucide-react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { WorkAssistantBridge } from '@/shared/bridge'
import type { FeatureModule } from '@/shared/modules/types'
import { renderShell } from '@/test/render'

import { featureModule as dashboard } from '@/modules/dashboard'
import { timeAgo } from '@/modules/dashboard/ActivityWidget'
import { greeting } from '@/modules/dashboard/DashboardPage'
import { featureModule as performance } from '@/modules/performance'
import { featureModule as todos } from '@/modules/todos'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const TODAY = new Date().toLocaleDateString('sv')
const DAY = { kind: 'day', start: TODAY, end: TODAY }
const calls: string[] = []

function todo(id: string, title: string, extra: object = {}) {
  return {
    id,
    title,
    notes: null,
    status: 'open',
    priority: 'medium',
    due_date: TODAY,
    overdue: false,
    tags: [],
    links: [],
    created_at: '2026-12-08T15:00:00Z',
    completed_at: null,
    deleted: false,
    version: 1,
    ...extra,
  }
}

function goal(id: string, title: string, extra: object = {}) {
  return {
    id,
    title,
    period: DAY,
    kind: 'counter',
    target: 3,
    progress: 1,
    achieved: false,
    parent_id: null,
    status: 'active',
    created_at: '2026-12-08T15:00:00Z',
    version: 1,
    ...extra,
  }
}

let todoItems: ReturnType<typeof todo>[] = []

beforeEach(() => {
  calls.length = 0
  todoItems = [
    todo('1', 'Review CET-88', { priority: 'high' }),
    todo('2', 'Old one', { overdue: true }),
    ...Array.from({ length: 7 }, (_, i) => todo(`x${i}`, `Extra ${i}`)),
  ]
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = decodeURIComponent(new URL(request.url).pathname)
    calls.push(`${request.method} ${path}`)
    if (path === '/api/v1/todos') return json({ items: todoItems })
    if (path === '/api/v1/todos/1:complete') {
      todoItems = todoItems.filter((t) => t.id !== '1')
      return json(todo('1', 'Review CET-88', { status: 'done' }))
    }
    if (path === '/api/v1/performance/goals') {
      return json({
        day: DAY,
        week: { ...DAY, kind: 'week' },
        month: { ...DAY, kind: 'month' },
        goals: [
          goal('g1', 'Close 3 todos', { kind: 'todos_closed' }),
          goal('g2', 'Ship M1', {
            period: { ...DAY, kind: 'week' },
            kind: 'checkbox',
            target: 1,
            progress: 1,
            achieved: true,
          }),
          goal('g3', 'Read', { period: { ...DAY, kind: 'week' } }),
        ],
      })
    }
    if (path === '/api/v1/activity') {
      return json({
        items: [
          {
            id: 'a1',
            kind: 'todos.todo_completed',
            item: { module: 'todos', type: 'todo', id: '9' },
            summary: 'Completed Write the plan',
            metadata: {},
            occurred_at: new Date().toISOString(),
            recorded_at: new Date().toISOString(),
          },
        ],
        next_cursor: null,
      })
    }
    return json({ status: 'ok', version: '0.1.0', database: 'ok' })
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
  delete window.workAssistant
})

const widget = (title: string) => screen.getByRole('region', { name: title })

describe('Dashboard', () => {
  it('DSH-FR-01: shows the widgets of every module, in order', async () => {
    renderShell([dashboard, todos, performance], '/dashboard')

    expect(screen.getByRole('heading', { name: greeting() })).toBeInTheDocument()
    await screen.findByRole('list', { name: "Today's todos" })
    const titles = screen
      .getAllByRole('region')
      .map((r) => r.getAttribute('aria-label'))
      .filter((t) => t !== null)
    expect(titles).toEqual(["Today's todos", "Today's goals", 'Recent activity'])
  })

  it("F7 widget: today's top 7, overdue marked, check in place", async () => {
    renderShell([dashboard, todos, performance], '/dashboard')
    const todosWidget = widget("Today's todos")

    const items = await within(todosWidget).findAllByRole('listitem')
    expect(items).toHaveLength(7)
    expect(within(todosWidget).getByText('+2 more')).toHaveAttribute('href', '/todos')
    expect(within(items[1] ?? todosWidget).getByText('overdue')).toBeInTheDocument()
    expect(within(todosWidget).getByRole('textbox', { name: 'New todo' })).toBeInTheDocument()

    await userEvent.click(
      within(todosWidget).getByRole('checkbox', { name: 'Check Review CET-88' }),
    )

    await waitFor(() =>
      expect(within(todosWidget).queryByText('Review CET-88')).not.toBeInTheDocument(),
    )
    expect(calls).toContain('POST /api/v1/todos/1:complete')
  })

  it('F6 widget: day goals with progress, week at a glance', async () => {
    renderShell([dashboard, todos, performance], '/dashboard')
    const goals = widget("Today's goals")

    expect(await within(goals).findByText('Close 3 todos')).toBeInTheDocument()
    expect(within(goals).getByText('1/3')).toBeInTheDocument()
    expect(within(goals).getByText('1/2 achieved')).toBeInTheDocument()
    expect(within(goals).queryByText('Month')).not.toBeInTheDocument() // no month goals
  })

  it('shows recent activity', async () => {
    renderShell([dashboard, todos, performance], '/dashboard')

    expect(
      await within(widget('Recent activity')).findByText('Completed Write the plan'),
    ).toBeInTheDocument()
    expect(within(widget('Recent activity')).getByText('just now')).toBeInTheDocument()
  })

  it('DSH-FR-03: quick actions open the quick-add window or navigate', async () => {
    const showQuickAdd = vi.fn()
    window.workAssistant = { platform: 'darwin', showQuickAdd } as unknown as WorkAssistantBridge
    const { router } = renderShell([dashboard, todos, performance], '/dashboard')
    const actions = screen.getByRole('navigation', { name: 'Quick actions' })

    await userEvent.click(within(actions).getByRole('button', { name: /New todo/ }))
    expect(showQuickAdd).toHaveBeenCalledOnce()

    await userEvent.click(within(actions).getByRole('link', { name: /Add goal/ }))
    expect(router.state.location.pathname).toBe('/performance')
  })

  it('DSH-NFR-02 + acceptance: a new module adds a widget; a failing one shows an error tile', async () => {
    function Broken(): never {
      throw new Error('boom')
    }
    const extra: FeatureModule = {
      id: 'extra',
      nav: { label: 'Extra', icon: Star, order: 50 },
      path: 'extra',
      page: () => null,
      widgets: [
        { id: 'extra.hello', title: 'Hello', order: 1, component: () => <p>Hello widget</p> },
        { id: 'extra.broken', title: 'Broken', order: 2, component: Broken },
      ],
    }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    renderShell([dashboard, extra], '/dashboard')

    expect(within(widget('Hello')).getByText('Hello widget')).toBeInTheDocument()
    expect(within(widget('Broken')).getByRole('alert')).toHaveTextContent(
      'Could not show this: boom',
    )
    expect(within(widget('Recent activity'))).toBeTruthy()
  })
})

describe('helpers', () => {
  it('greets by time of day', () => {
    expect(greeting(new Date(2026, 11, 8, 9))).toBe('Good morning')
    expect(greeting(new Date(2026, 11, 8, 14))).toBe('Good afternoon')
    expect(greeting(new Date(2026, 11, 8, 20))).toBe('Good evening')
  })

  it('says how long ago', () => {
    const now = new Date('2026-12-08T15:00:00Z')
    expect(timeAgo('2026-12-08T14:59:40Z', now)).toBe('just now')
    expect(timeAgo('2026-12-08T14:45:00Z', now)).toBe('15 min ago')
    expect(timeAgo('2026-12-08T12:00:00Z', now)).toBe('3 h ago')
    expect(timeAgo('2026-12-06T12:00:00Z', now)).toBe('Dec 6')
  })
})
