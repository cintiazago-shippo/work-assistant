import { act, createEvent, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { Todo } from './api'
import { localToday } from './format'
import { useUndo } from '@/shared/lib/undo'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const TODAY = localToday()

function todo(id: string, title: string, extra: Partial<Todo> = {}): Todo {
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

/** A tiny in-memory backend: enough of /api/v1/todos to drive the page. */
let todos: Todo[] = []
let calls: { method: string; path: string; body?: unknown; ifMatch?: string | null }[] = []

function view(name: string): Todo[] {
  const live = todos.filter((t) => !t.deleted)
  if (name === 'done') return live.filter((t) => t.status === 'done')
  if (name === 'overdue') return live.filter((t) => t.status === 'open' && t.overdue)
  if (name === 'upcoming') return live.filter((t) => t.status === 'open' && t.due_date > TODAY)
  return live.filter((t) => t.status === 'open' && t.due_date <= TODAY)
}

beforeEach(() => {
  todos = []
  calls = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const path = decodeURIComponent(url.pathname)
    const body =
      request.method === 'GET' || request.method === 'DELETE'
        ? undefined
        : await request.json().catch(() => undefined)
    calls.push({ method: request.method, path, body, ifMatch: request.headers.get('if-match') })
    const find = (id: string) => todos.find((t) => t.id === id)

    if (path === '/api/v1/todos' && request.method === 'GET') {
      return json({ items: view(url.searchParams.get('view') ?? 'today') })
    }
    if (path === '/api/v1/todos/summary') {
      const open = view('today')
      const overdue = open.filter((t) => t.overdue).length
      return json({ open_today: open.length - overdue, overdue, done_today: view('done').length })
    }
    if (path === '/api/v1/todos:parse' || path === '/api/v1/todos') {
      const text = (body as { text: string }).text
      const parsed = {
        title: text.replace(/ ?!high| ?#\w+/g, ''),
        priority: text.includes('!high') ? 'high' : 'medium',
        tags: [...text.matchAll(/#(\w+)/g)].map((m) => m[1]),
        due_date: TODAY,
        links: [],
      }
      if (path.endsWith(':parse')) return json(parsed)
      const created = todo(String(todos.length + 1), parsed.title, {
        priority: parsed.priority as Todo['priority'],
      })
      todos.push(created)
      return json(created, 201)
    }
    if (path === '/api/v1/todos:move-overdue-to-today') {
      const moved = todos.filter((t) => t.overdue)
      moved.forEach((t) => Object.assign(t, { overdue: false, due_date: TODAY }))
      return json({ moved: moved.length })
    }
    const [, id, action] = /^\/api\/v1\/todos\/([^/:]+):?(\w+)?$/.exec(path) ?? []
    const item = id ? find(id) : undefined
    if (!item) return json({ status: 404, code: 'NOT_FOUND', title: 'Not found', type: 'x' }, 404)
    if (request.method === 'DELETE') {
      item.deleted = true
      return new Response(null, { status: 204 })
    }
    if (request.method === 'PATCH') Object.assign(item, body, { version: item.version + 1 })
    if (action === 'complete') Object.assign(item, { status: 'done' })
    if (action === 'reopen') Object.assign(item, { status: 'open' })
    if (action === 'restore') item.deleted = false
    if (action === 'move') {
      const { after_id, before_id } = body as { after_id: string | null; before_id: string | null }
      todos = todos.filter((t) => t !== item)
      const index = before_id
        ? todos.findIndex((t) => t.id === before_id)
        : todos.findIndex((t) => t.id === after_id) + 1
      todos.splice(index, 0, item)
    }
    return json(item)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
  useUndo.setState({ entry: null })
})

const rows = () => within(screen.getByRole('list', { name: 'Todos' })).getAllByRole('listitem')
const titles = () => rows().map((r) => r.getAttribute('aria-label'))
const rowAt = (index: number): HTMLElement => {
  const row = rows()[index]
  if (!row) throw new Error(`no row ${index}`)
  return row
}

describe('Todos page', () => {
  it('TOD-FR-01: previews the quick-add line, then adds it and keeps the focus', async () => {
    renderShell([featureModule], '/todos')
    expect(await screen.findByText('Nothing to do today')).toBeInTheDocument()

    const input = screen.getByRole('textbox', { name: 'New todo' })
    await userEvent.type(input, 'Ship it !high #release')
    const preview = await screen.findByLabelText('Preview')
    expect(within(preview).getByText('high')).toBeInTheDocument()
    expect(within(preview).getByText('release')).toBeInTheDocument()
    expect(within(preview).getByText('Today')).toBeInTheDocument()

    await userEvent.keyboard('{Enter}')

    expect(await screen.findByRole('listitem', { name: 'Ship it' })).toBeInTheDocument()
    expect(input).toHaveValue('')
    expect(input).toHaveFocus()
  })

  it('TOD-FR-09: a todo added from Claude Code is marked as such', async () => {
    todos = [todo('1', 'Review CET-88', { source: 'mcp' }), todo('2', 'Typed here')]
    renderShell([featureModule], '/todos')

    const fromMcp = await screen.findByRole('listitem', { name: 'Review CET-88' })
    expect(within(fromMcp).getByText('via Claude Code')).toBeInTheDocument()
    const typed = screen.getByRole('listitem', { name: 'Typed here' })
    expect(within(typed).queryByText('via Claude Code')).not.toBeInTheDocument()
  })

  it('TOD-FR-03: checking a todo moves it to Done', async () => {
    todos = [todo('1', 'Write plan'), todo('2', 'Review PR')]
    renderShell([featureModule], '/todos')

    await userEvent.click(await screen.findByRole('checkbox', { name: 'Check Write plan' }))

    await waitFor(() => expect(titles()).toEqual(['Review PR']))
    expect(calls).toContainEqual(expect.objectContaining({ path: '/api/v1/todos/1:complete' }))
    await userEvent.click(screen.getByRole('tab', { name: /Done/ }))
    expect(await screen.findByRole('listitem', { name: 'Write plan' })).toBeInTheDocument()
  })

  it('TOD-FR-03: delete offers Undo, which restores the todo', async () => {
    todos = [todo('1', 'Draft doc'), todo('2', 'Other')]
    renderShell([featureModule], '/todos')

    await userEvent.click(await screen.findByRole('button', { name: 'Delete Draft doc' }))
    await waitFor(() => expect(titles()).toEqual(['Other']))
    const toast = screen.getByRole('status')
    expect(toast).toHaveTextContent('Deleted “Draft doc”')

    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }))

    await waitFor(() => expect(titles()).toEqual(['Draft doc', 'Other']))
    expect(calls).toContainEqual(expect.objectContaining({ path: '/api/v1/todos/1:restore' }))
  })

  it('TOD-FR-03: keyboard moves the focus, reorders with ⌥↓ and checks with Space', async () => {
    todos = [todo('1', 'a'), todo('2', 'b'), todo('3', 'c')]
    renderShell([featureModule], '/todos')
    await screen.findByRole('listitem', { name: 'a' })

    rows()[0]?.focus()
    const lists = () => calls.filter((c) => c.method === 'GET' && c.path === '/api/v1/todos').length
    const listsBefore = lists()
    await userEvent.keyboard('{Alt>}{ArrowDown}{/Alt}')

    await waitFor(() => expect(titles()).toEqual(['b', 'a', 'c']))
    // Let the refetch after the move land first: on a busy machine it re-renders the list
    // after 'j' and the focus assertion below raced it.
    await waitFor(() => expect(lists()).toBeGreaterThan(listsBefore))
    expect(calls).toContainEqual(
      expect.objectContaining({
        path: '/api/v1/todos/1:move',
        body: { after_id: '2', before_id: '3' },
      }),
    )

    await waitFor(() => expect(screen.getByRole('listitem', { name: 'a' })).toHaveFocus())
    await userEvent.keyboard('j')
    expect(screen.getByRole('listitem', { name: 'c' })).toHaveFocus()
    await userEvent.keyboard(' ')
    await waitFor(() => expect(titles()).toEqual(['b', 'a']))
  })

  it('TOD-FR-03: inline edit sends only the changes with If-Match', async () => {
    todos = [todo('1', 'Old title')]
    renderShell([featureModule], '/todos')

    ;(await screen.findByRole('listitem', { name: 'Old title' })).focus()
    await userEvent.keyboard('{Enter}')
    const title = screen.getByRole('textbox', { name: 'Title' })
    await userEvent.clear(title)
    await userEvent.type(title, 'New title{Enter}')

    expect(await screen.findByRole('listitem', { name: 'New title' })).toBeInTheDocument()
    expect(calls).toContainEqual({
      method: 'PATCH',
      path: '/api/v1/todos/1',
      body: { title: 'New title' },
      ifMatch: '1',
    })
  })

  it('TOD-FR-03: tags and notes are edited in place; ⌘Enter saves, empty notes clear', async () => {
    todos = [todo('1', 'Review', { tags: ['reviews'] })]
    renderShell([featureModule], '/todos')

    ;(await screen.findByRole('listitem', { name: 'Review' })).focus()
    await userEvent.keyboard('{Enter}')
    const tags = screen.getByRole('textbox', { name: 'Tags' })
    expect(tags).toHaveValue('reviews')
    await userEvent.clear(tags)
    await userEvent.type(tags, '#Reviews, q4 q4')
    const notes = screen.getByRole('textbox', { name: 'Notes' })
    await userEvent.type(notes, 'Line one{Enter}line two') // Enter adds a line
    expect(screen.getByRole('textbox', { name: 'Notes' })).toBeInTheDocument()
    await userEvent.keyboard('{Control>}{Enter}{/Control}')

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'PATCH',
        path: '/api/v1/todos/1',
        body: { tags: ['reviews', 'q4'], notes: 'Line one\nline two' },
        ifMatch: '1',
      }),
    )
    const row = await screen.findByRole('listitem', { name: 'Review' })
    expect(
      within(row).getByRole('button', { name: 'Notes: Line one\nline two' }),
    ).toBeInTheDocument()

    await userEvent.click(within(row).getByRole('button', { name: /^Notes:/ }))
    await userEvent.clear(screen.getByRole('textbox', { name: 'Notes' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'PATCH',
        path: '/api/v1/todos/1',
        body: { notes: null },
        ifMatch: '2',
      }),
    )
  })

  it("TOD-FR-03: more than 10 tags can't be saved", async () => {
    todos = [todo('1', 'Busy')]
    renderShell([featureModule], '/todos')

    ;(await screen.findByRole('listitem', { name: 'Busy' })).focus()
    await userEvent.keyboard('{Enter}')
    await userEvent.type(screen.getByRole('textbox', { name: 'Tags' }), 'a b c d e f g h i j k')
    expect(screen.getByRole('alert')).toHaveTextContent('At most 10 tags.')
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })

  it('TOD-FR-06: overdue todos come first with a banner to move them all to today', async () => {
    todos = [todo('1', 'Old', { overdue: true, due_date: '2026-01-01' }), todo('2', 'New')]
    renderShell([featureModule], '/todos')

    expect(await screen.findByText(/1 todo is overdue/)).toBeInTheDocument()
    expect(within(rowAt(0)).getByRole('button', { name: 'Move to today' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Move all to today' }))

    await waitFor(() => expect(screen.queryByText(/is overdue/)).not.toBeInTheDocument())
    expect(calls).toContainEqual(
      expect.objectContaining({ path: '/api/v1/todos:move-overdue-to-today' }),
    )
  })

  it('shows links in the title as clickable links', async () => {
    todos = [
      todo('1', 'Review CET-88', {
        links: [
          { system: 'jira', key: 'CET-88', url: 'https://shippo.atlassian.net/browse/CET-88' },
        ],
      }),
    ]
    renderShell([featureModule], '/todos')

    const link = await screen.findByRole('link', { name: 'CET-88' })
    expect(link).toHaveAttribute('href', 'https://shippo.atlassian.net/browse/CET-88')
    expect(link).toHaveAttribute('target', '_blank')
  })

  it('the undo toast disappears after 5 s', () => {
    vi.useFakeTimers()
    try {
      useUndo.getState().offer('Deleted x', () => {})
      expect(useUndo.getState().entry).not.toBeNull()
      act(() => vi.advanceTimersByTime(5000))
      expect(useUndo.getState().entry).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('drag and drop', () => {
  it('TOD-FR-03: dropping a row above another moves it there', async () => {
    todos = [todo('1', 'a'), todo('2', 'b'), todo('3', 'c')]
    renderShell([featureModule], '/todos')
    await screen.findByRole('listitem', { name: 'c' })
    const a = rowAt(0)
    const c = rowAt(2)
    // jsdom has no layout: put "a" at y 10..30 so y 0 is above its middle.
    a.getBoundingClientRect = () => ({ top: 10, height: 20 }) as DOMRect

    fireEvent.dragStart(c, { dataTransfer: { effectAllowed: '' } })
    const over = createEvent.dragOver(a)
    Object.defineProperty(over, 'clientY', { value: 0 }) // jsdom drops it from the init
    fireEvent(a, over)
    fireEvent.drop(a)

    await waitFor(() => expect(titles()).toEqual(['c', 'a', 'b']))
    expect(calls).toContainEqual(
      expect.objectContaining({
        path: '/api/v1/todos/3:move',
        body: { after_id: null, before_id: '1' },
      }),
    )
  })
})
