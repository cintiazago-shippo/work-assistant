/** The dashboard with the Tasks module (F1, S3.3): Active tasks widget and New task. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule as dashboard } from '@/modules/dashboard'
import { featureModule as tasks } from '@/modules/tasks'
import { useNewTask } from '@/modules/tasks/newTask'

let backend: ReturnType<typeof fakeTasks>

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  backend = fakeTasks([
    makeTask('1', 'Rate cache warm-up', {
      jira: jira('CET-102'),
      status: 'in_progress',
      active_run_ids: ['r1'],
    }),
    makeTask('2', 'Webhook signature v2', { jira: jira('CET-90'), status: 'in_review' }),
    makeTask('3', 'Still in backlog', { jira: jira('CET-131') }),
    makeTask('4', 'Shipped', { jira: jira('CET-79'), status: 'done' }),
  ])
  const base = backend.fetch
  // The dashboard's own activity widget asks for the log.
  vi.stubGlobal('fetch', async (request: Request) =>
    new URL(request.url).pathname === '/api/v1/activity'
      ? new Response(JSON.stringify({ items: [] }), {
          headers: { 'content-type': 'application/json' },
        })
      : base(request),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  useNewTask.setState({ open: false })
})

it('lists only planning, in-progress and in-review tasks', async () => {
  renderShell([dashboard, tasks], '/dashboard')
  const widget = await screen.findByRole('list', { name: 'Active tasks' })
  const rows = within(widget).getAllByRole('link')
  expect(rows.map((r) => r.getAttribute('href'))).toEqual(['/tasks/1', '/tasks/2'])
  expect(within(widget).getByText('In progress · Agent running')).toBeInTheDocument()
  expect(within(widget).queryByText('Still in backlog')).not.toBeInTheDocument()
})

it('Done when: from the dashboard, a task from a Jira key with a repo, then the board', async () => {
  const { router } = renderShell([dashboard, tasks], '/dashboard')
  await userEvent.click(await screen.findByRole('button', { name: /New task/ }))
  const dialog = screen.getByRole('dialog', { name: 'New task' })
  await userEvent.type(within(dialog).getByRole('textbox', { name: 'Jira key or title' }), 'CET-88')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Create task' }))
  const picker = await screen.findByRole('dialog', { name: 'Pick the repos' })
  await userEvent.click(await within(picker).findByRole('checkbox', { name: 'manifestService' }))
  await userEvent.click(within(picker).getByRole('button', { name: 'Save repos' }))
  await waitFor(() => expect(router.state.location.pathname).toBe('/tasks/100'))
  expect(backend.state.tasks.find((t) => t.id === '100')?.repos).toEqual([
    { path: `${ROOT}/manifestService`, name: 'manifestService', base_branch: 'main' },
  ])

  await router.navigate('/tasks')
  const backlog = await screen.findByRole('region', { name: 'Backlog' })
  const card = within(backlog).getByRole('listitem', { name: /CET-88/ })
  expect(within(card).getByText('manifestService')).toBeInTheDocument()
})
