/** The dashboard with the Tasks module (F1, S3.3): Active tasks widget and New task. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makePlan, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule as agents } from '@/modules/agents'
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
    makeTask('2', 'Webhook signature v2', {
      jira: jira('CET-90'),
      status: 'in_review',
      // Step 2's draft PR waits for my approval (S3.6).
      steps: [
        {
          n: 2,
          branch: 'wa/CET-90-2-verify',
          start_point: null,
          status: 'done',
          run_ids: ['r2'],
          run_id: 'r2',
          started_at: '2026-12-15T13:00:00Z',
          finished_at: '2026-12-15T13:10:00Z',
          cost_usd: 0.5,
          summary: null,
          reason: null,
          pr: {
            status: 'proposed',
            title: 'feat: verify signatures v2',
            body: '',
            head: 'wa/CET-90-2-verify',
            base: 'main',
            diff_stat: '',
            commits: [],
            number: null,
            url: null,
            error: null,
            opened_at: null,
            rewritten: false,
          },
        },
      ],
    }),
    makeTask('3', 'Still in backlog', { jira: jira('CET-131') }),
    makeTask('4', 'Shipped', { jira: jira('CET-79'), status: 'done' }),
    makeTask('5', 'Partner instrumentation', {
      jira: jira('CET-77'),
      status: 'planning',
      plan: makePlan(),
    }),
  ])
  const base = backend.fetch
  const json = (body: unknown) =>
    new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname
    // The dashboard's and the agents module's own widgets.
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
    return base(request)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useNewTask.setState({ open: false })
})

it('lists only planning, in-progress and in-review tasks', async () => {
  renderShell([dashboard, tasks], '/dashboard')
  const widget = await screen.findByRole('list', { name: 'Active tasks' })
  const rows = within(widget).getAllByRole('link')
  expect(rows.map((r) => r.getAttribute('href'))).toEqual(['/tasks/1', '/tasks/2', '/tasks/5'])
  expect(within(widget).getByText('Planning · Plan ready: approve')).toBeInTheDocument()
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

it('DSH-FR-02: a plan to approve waits for me next to agent approvals', async () => {
  renderShell([dashboard, tasks, agents], '/dashboard')
  const waiting = await screen.findByRole('list', { name: 'Waiting for you' })
  const item = await within(waiting).findByRole('link', { name: /Plan ready to approve · CET-77/ })
  expect(item).toHaveAttribute('href', '/tasks/5')
  // S3.6: a draft PR to approve too.
  const pr = within(waiting).getByRole('link', { name: /PR ready to open · CET-90 step 2/ })
  expect(pr).toHaveAttribute('href', '/tasks/2?tab=progress')
  expect(pr).toHaveTextContent('feat: verify signatures v2')
})
