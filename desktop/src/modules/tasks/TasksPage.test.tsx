import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { isJiraKey, statusLine } from './format'
import { useNewTask } from './newTask'

let backend: ReturnType<typeof fakeTasks>

function start(tasks = [] as ReturnType<typeof makeTask>[], path = '/tasks') {
  backend = fakeTasks(tasks)
  vi.stubGlobal('fetch', backend.fetch)
  return renderShell([featureModule], path)
}

const calls = (method: string, suffix: string) =>
  backend.state.calls.filter((c) => c.method === method && c.path.endsWith(suffix))

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useNewTask.setState({ open: false })
})

const BOARD = [
  makeTask('1', 'Add retry metrics', { jira: jira('CET-131'), updated_at: '2026-12-14T16:00:00Z' }),
  makeTask('2', 'Rate cache warm-up on deploy', {
    jira: jira('CET-102'),
    status: 'in_progress',
    repos: [{ path: `${ROOT}/rating`, name: 'rating', base_branch: 'main' }],
    active_run_ids: ['r1'],
  }),
  makeTask('3', 'Spike: caching', { status: 'cancelled' }),
]

describe('format', () => {
  it('tells Jira keys from titles', () => {
    expect(['CET-88', ' cet-88 ', 'ABC2-1'].map(isJiraKey)).toEqual([true, true, true])
    expect(['Fix CET-88', 'CET', 'CET-', '88'].map(isJiraKey)).toEqual([false, false, false, false])
  })

  it('says what a card is waiting for', () => {
    const now = new Date('2026-12-14T17:00:00Z')
    expect(statusLine(makeTask('1', 'x', { jira: jira('CET-1') }), now).text).toBe(
      'No repo yet: pick one',
    )
    expect(statusLine(BOARD[1] ?? makeTask('x', 'x'), now)).toEqual({
      text: 'Agent running',
      tone: 'active',
    })
    const repo = [{ path: '/r', name: 'r', base_branch: 'main' }]
    expect(statusLine(makeTask('1', 'x', { jira: jira('CET-1'), repos: repo }), now).text).toBe(
      'Imported from Jira · 2 h ago',
    )
  })
})

describe('board and list (F3)', () => {
  it('shows a column per status with counts; cancelled only in the list', async () => {
    start(BOARD)
    const backlog = await screen.findByRole('region', { name: 'Backlog' })
    expect(within(backlog).getByText('Add retry metrics')).toBeInTheDocument()
    expect(within(backlog).getByText('1')).toBeInTheDocument()
    const working = screen.getByRole('region', { name: 'In progress' })
    expect(within(working).getByText('Agent running')).toBeInTheDocument()
    expect(within(working).getByText('rating')).toBeInTheDocument()
    expect(screen.queryByText('Spike: caching')).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'list' }))
    const table = screen.getByRole('table', { name: 'Tasks' })
    expect(within(table).queryByText('Spike: caching')).not.toBeInTheDocument()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'all')
    expect(within(table).getByText('Spike: caching')).toBeInTheDocument()
  })

  it('filters by text, key and repo', async () => {
    start(BOARD)
    await screen.findByText('Add retry metrics')
    await userEvent.type(screen.getByRole('textbox', { name: 'Search tasks' }), 'cet-102')
    expect(screen.queryByText('Add retry metrics')).not.toBeInTheDocument()
    expect(screen.getByText('Rate cache warm-up on deploy')).toBeInTheDocument()
    await userEvent.clear(screen.getByRole('textbox', { name: 'Search tasks' }))
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Repo' }), `${ROOT}/rating`)
    expect(screen.queryByText('Add retry metrics')).not.toBeInTheDocument()
  })

  it('M3-D12: moves a card with Move to… and by drag and drop', async () => {
    start(BOARD)
    await screen.findByText('Add retry metrics')
    await userEvent.click(screen.getByRole('button', { name: 'Move CET-131' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move to Planning' }))
    await waitFor(() =>
      expect(
        within(screen.getByRole('region', { name: 'Planning' })).getByText('Add retry metrics'),
      ).toBeInTheDocument(),
    )
    expect(calls('POST', '/tasks/1:status')[0]?.body).toEqual({ status: 'planning' })

    const card = screen.getByRole('listitem', { name: 'CET-131 Add retry metrics' })
    const data = new Map<string, string>()
    const dataTransfer = {
      setData: (k: string, v: string) => data.set(k, v),
      getData: (k: string) => data.get(k) ?? '',
      get types() {
        return [...data.keys()]
      },
      effectAllowed: '',
    }
    fireEvent.dragStart(card, { dataTransfer })
    const review = screen.getByRole('region', { name: 'In review' })
    fireEvent.dragOver(review, { dataTransfer })
    fireEvent.drop(review, { dataTransfer })
    await waitFor(() => expect(within(review).getByText('Add retry metrics')).toBeInTheDocument())
  })

  it('puts the card back with the reason when the move is refused', async () => {
    start(BOARD)
    backend.state.refuse.set('done', 'a run is still active')
    await screen.findByText('Rate cache warm-up on deploy')
    await userEvent.click(screen.getByRole('button', { name: 'Move CET-102' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move to Done' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('a run is still active')
    expect(
      within(screen.getByRole('region', { name: 'In progress' })).getByText(
        'Rate cache warm-up on deploy',
      ),
    ).toBeInTheDocument()
  })

  it('arrow keys move between cards, m opens the menu, Enter opens the task', async () => {
    const { router } = start(BOARD)
    const first = await screen.findByRole('link', { name: 'Add retry metrics' })
    first.focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('link', { name: 'Rate cache warm-up on deploy' })).toHaveFocus()
    await userEvent.keyboard('m')
    expect(screen.getByRole('menu', { name: 'Move CET-102' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    screen.getByRole('link', { name: 'Rate cache warm-up on deploy' }).focus()
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(router.state.location.pathname).toBe('/tasks/2'))
  })

  it('shows an empty state that opens New task', async () => {
    start([])
    await userEvent.click(await screen.findByRole('button', { name: 'New task' }))
    expect(screen.getByRole('dialog', { name: 'New task' })).toBeInTheDocument()
  })
})

describe('New task (TSK-FR-01, 02, M3-D13, M3-D15)', () => {
  it('⌘N or Ctrl+N creates from a Jira key, then saves the picked repos', async () => {
    const { router } = start([])
    await screen.findByText('No tasks yet')
    await userEvent.keyboard('{Control>}n{/Control}{Meta>}n{/Meta}')
    const dialog = screen.getByRole('dialog', { name: 'New task' })
    await userEvent.type(
      within(dialog).getByRole('textbox', { name: 'Jira key or title' }),
      'cet-88',
    )
    expect(within(dialog).getByText(/come from CET-88/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create task' }))
    expect(calls('POST', '/api/v1/tasks')[0]?.body).toEqual({ jira_key: 'CET-88' })

    const picker = await screen.findByRole('dialog', { name: 'Pick the repos' })
    const suggested = await within(picker).findByRole('list', { name: 'Suggested repos' })
    expect(within(suggested).getByText('Matches component manifests')).toBeInTheDocument()
    await userEvent.click(within(picker).getByRole('checkbox', { name: 'manifestService' }))
    await userEvent.click(within(picker).getByRole('checkbox', { name: 'rating' }))
    const branch = within(picker).getByRole('textbox', { name: 'Base branch for rating' })
    await userEvent.clear(branch)
    await userEvent.type(branch, 'release')
    await userEvent.click(within(picker).getByRole('button', { name: 'Save repos' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/tasks/100'))
    const [put] = calls('PUT', '/tasks/100/repos')
    expect(put?.ifMatch).toBe('1')
    expect(put?.body).toEqual({
      repos: [
        { path: `${ROOT}/manifestService`, base_branch: 'main' },
        { path: `${ROOT}/rating`, base_branch: 'release' },
      ],
    })
    expect(
      await screen.findByRole('heading', { name: 'Partner instrumentation for /manifests' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('creates by hand when the text is not a key; Skip leaves repos empty', async () => {
    start([])
    act(() => useNewTask.getState().show())
    const dialog = await screen.findByRole('dialog', { name: 'New task' })
    await userEvent.type(
      within(dialog).getByRole('textbox', { name: 'Jira key or title' }),
      'Spike: caching',
    )
    await userEvent.type(within(dialog).getByRole('textbox', { name: /Description/ }), 'Try Redis')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create task' }))
    expect(calls('POST', '/api/v1/tasks')[0]?.body).toEqual({
      title: 'Spike: caching',
      description_md: 'Try Redis',
    })
    const picker = await screen.findByRole('dialog', { name: 'Pick the repos' })
    await within(picker).findByRole('list', { name: 'Other repos' })
    await userEvent.click(within(picker).getByRole('button', { name: 'Skip' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(calls('PUT', '/repos')).toEqual([])
  })

  it('allows at most 5 repos', async () => {
    start([makeTask('7', 'x', { jira: jira('CET-7') })], '/tasks/7?repos=1')
    backend.state.repos = Array.from({ length: 7 }, (_, i) => ({
      name: `repo${i}`,
      base: 'main',
      score: 0,
      reasons: [],
    }))
    const picker = await screen.findByRole('dialog', { name: 'Repos for this task' })
    const boxes = await within(picker).findAllByRole('checkbox')
    for (const box of boxes.slice(0, 5)) await userEvent.click(box)
    expect(boxes[5]).toBeDisabled()
    expect(within(picker).getByText('5 of 5 chosen')).toBeInTheDocument()
  })

  it('explains each error', async () => {
    start([makeTask('9', 'Partner instrumentation', { jira: jira('CET-88') })])
    act(() => useNewTask.getState().show())
    const dialog = await screen.findByRole('dialog', { name: 'New task' })
    const field = within(dialog).getByRole('textbox', { name: 'Jira key or title' })
    const create = within(dialog).getByRole('button', { name: 'Create task' })

    await userEvent.type(field, 'CET-88')
    await userEvent.click(create)
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('CET-88 already has a task')
    expect(within(dialog).getByRole('link', { name: 'Open it' })).toHaveAttribute(
      'href',
      '/tasks/9',
    )

    await userEvent.clear(field)
    await userEvent.type(field, 'CET-999')
    await userEvent.click(create)
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Jira has no CET-999')

    backend.state.jiraConnected = false
    await userEvent.clear(field)
    await userEvent.type(field, 'CET-1')
    await userEvent.click(create)
    expect(await within(dialog).findByRole('alert')).toHaveTextContent("Atlassian isn't connected")
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create without Jira' }))
    expect(calls('POST', '/api/v1/tasks').at(-1)?.body).toEqual({ title: 'CET-1' })
    expect(await screen.findByRole('dialog', { name: 'Pick the repos' })).toBeInTheDocument()
  })

  it('M3-D13: ⌘N does nothing outside Tasks and the dashboard', async () => {
    start([], '/todos')
    await userEvent.keyboard('{Control>}n{/Control}{Meta>}n{/Meta}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('task detail (F3 UI, M3-D14)', () => {
  const task = makeTask('5', 'Partner instrumentation for /manifests', {
    jira: jira('CET-88', { labels: ['whatnot'], parent_key: 'CET-1' }),
    description_md: 'AC:\n* Add the manifests tab',
    status: 'planning',
    repos: [{ path: `${ROOT}/manifestService`, name: 'manifestService', base_branch: 'main' }],
    active_run_ids: ['r1'],
  })

  it('shows the header, the ticket and the six tabs', async () => {
    start([task], '/tasks/5')
    expect(await screen.findByRole('heading', { name: task.title })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /CET-88 in Jira/ })).toHaveAttribute(
      'href',
      'https://shippo.atlassian.net/browse/CET-88',
    )
    expect(screen.getByText('manifestService')).toBeInTheDocument()
    expect(screen.getByText(/Add the manifests tab/)).toBeInTheDocument()
    expect(screen.getByText('whatnot')).toBeInTheDocument()
    const tabs = screen.getAllByRole('tab').map((t) => t.textContent)
    expect(tabs).toEqual(['Plan', 'Progress', 'Agents1', 'Outcomes', 'Context', 'Notes'])

    await userEvent.click(screen.getByRole('tab', { name: 'Plan' }))
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'Progress' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('No steps yet')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('tab', { name: /Agents/ }))
    expect(await screen.findByRole('link', { name: 'Step 1 · cache keys' })).toHaveAttribute(
      'href',
      '/agents?run=r1',
    )
    expect(screen.getByText('$0.64 of $5.00')).toBeInTheDocument()
  })

  it('edits the title and moves the task from the header', async () => {
    start([task], '/tasks/5')
    await userEvent.click(await screen.findByRole('button', { name: task.title }))
    const field = screen.getByRole('textbox', { name: 'Title' })
    await userEvent.clear(field)
    await userEvent.type(field, 'Manifests tab{Enter}')
    expect(await screen.findByRole('heading', { name: 'Manifests tab' })).toBeInTheDocument()
    expect(calls('PATCH', '/tasks/5')[0]).toMatchObject({
      body: { title: 'Manifests tab' },
      ifMatch: '1',
    })

    await userEvent.click(screen.getByRole('button', { name: 'Move CET-88' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move to In progress' }))
    expect(await screen.findByText('In progress')).toBeInTheDocument()
  })

  it('adds an outcome and undoes its removal (TSK-FR-07)', async () => {
    start([task], '/tasks/5?tab=outcomes')
    const form = await screen.findByRole('form', { name: 'Add outcome' })
    await userEvent.type(
      within(form).getByRole('textbox', { name: 'Link' }),
      'https://github.com/goshippo/x/pull/1',
    )
    await userEvent.type(
      within(form).getByRole('textbox', { name: 'Outcome title' }),
      'Draft PR #1',
    )
    await userEvent.click(within(form).getByRole('button', { name: 'Add outcome' }))
    const list = await screen.findByRole('list', { name: 'Outcomes' })
    expect(within(list).getByRole('link', { name: 'Draft PR #1' })).toHaveAttribute(
      'href',
      'https://github.com/goshippo/x/pull/1',
    )
    expect(calls('POST', '/tasks/5/outcomes')[0]?.body).toEqual({
      kind: 'pull_request',
      title: 'Draft PR #1',
      url: 'https://github.com/goshippo/x/pull/1',
      content_md: null,
    })

    await userEvent.click(screen.getByRole('button', { name: 'Remove Draft PR #1' }))
    await waitFor(() =>
      expect(screen.queryByRole('list', { name: 'Outcomes' })).not.toBeInTheDocument(),
    )
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }))
    expect(await screen.findByRole('link', { name: 'Draft PR #1' })).toBeInTheDocument()
    expect(calls('POST', '/tasks/5/outcomes')).toHaveLength(2)
  })

  it('saves notes with ⌘Enter and explains a conflict', async () => {
    start([task], '/tasks/5?tab=notes')
    const notes = await screen.findByRole('textbox', { name: 'Notes' })
    await userEvent.type(notes, 'ask Ana')
    await userEvent.keyboard('{Control>}{Enter}{/Control}')
    await waitFor(() => expect(calls('PATCH', '/tasks/5')).toHaveLength(1))
    expect(await screen.findByText('Saved')).toBeInTheDocument()
    expect(calls('PATCH', '/tasks/5')[0]).toMatchObject({
      body: { notes_md: 'ask Ana' },
      ifMatch: '1',
    })

    // Someone else saved in between: the next save is refused with 412.
    backend.state.tasks = backend.state.tasks.map((t) => ({ ...t, version: t.version + 5 }))
    await userEvent.type(notes, ' again')
    fireEvent.blur(notes)
    expect(await screen.findByRole('alert')).toHaveTextContent('Changed elsewhere')
  })

  it('a manual task has an editable description', async () => {
    start([makeTask('6', 'Spike', { description_md: 'old' })], '/tasks/6')
    const description = await screen.findByRole('textbox', { name: 'Description' })
    await userEvent.clear(description)
    await userEvent.type(description, 'Try Redis')
    fireEvent.blur(description)
    await waitFor(() =>
      expect(calls('PATCH', '/tasks/6')[0]?.body).toEqual({ description_md: 'Try Redis' }),
    )
  })

  it('a missing task says so', async () => {
    start([], '/tasks/nope')
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load this task')
  })
})
