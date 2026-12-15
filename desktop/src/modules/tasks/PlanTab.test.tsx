import { focusManager } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makePlan, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { statusLine } from './format'
import { toRequest } from './PlanEditor'

let backend: ReturnType<typeof fakeTasks>

const REPOS = [
  { path: `${ROOT}/manifestService`, name: 'manifestService', base_branch: 'main' },
  { path: `${ROOT}/rating`, name: 'rating', base_branch: 'develop' },
]

function start(task: ReturnType<typeof makeTask>, path = `/tasks/${task.id}`) {
  backend = fakeTasks([task])
  vi.stubGlobal('fetch', backend.fetch)
  return renderShell([featureModule], path)
}

const calls = (method: string, suffix: string) =>
  backend.state.calls.filter((c) => c.method === method && c.path.endsWith(suffix))

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})
afterEach(() => vi.unstubAllGlobals())

const base = { jira: jira('CET-88'), repos: REPOS }

describe('Plan tab (TSK-FR-03)', () => {
  it('needs a repo before planning', async () => {
    start(makeTask('1', 'Manifests', { jira: jira('CET-88') }))
    expect(await screen.findByRole('button', { name: 'Plan this task' })).toBeDisabled()
    expect(screen.getByRole('link', { name: 'Pick a repo first' })).toHaveAttribute(
      'href',
      '/tasks/1?repos=1',
    )
  })

  it('starts the planner and follows it live, then shows its plan', async () => {
    start(makeTask('1', 'Manifests', base))
    await userEvent.click(await screen.findByRole('button', { name: 'Plan this task' }))
    expect(calls('POST', '/tasks/1:plan')[0]?.body).toEqual({})

    const planner = await screen.findByRole('region', { name: 'Planner' })
    expect(within(planner).getByText('Planner running')).toBeInTheDocument()
    const log = await within(planner).findByRole('list', { name: 'Planner log' })
    expect(within(log).getByText('Reading the manifests code.')).toBeInTheDocument()
    expect(within(log).getByText('› Bash git log -5')).toBeInTheDocument()
    expect(within(log).queryByText(/Instructions:/)).not.toBeInTheDocument()
    expect(within(planner).getByText(/\$0.64 of \$5/)).toBeInTheDocument()

    // The run finishes: the task's events refetch it with the plan.
    backend.state.tasks = backend.state.tasks.map((t) => ({
      ...t,
      planner_run_id: null,
      active_run_ids: [],
      plan: makePlan(),
      version: t.version + 1,
    }))
    act(() => {
      focusManager.setFocused(false)
      focusManager.setFocused(true) // stands in for the live event (refetch)
    })
    const steps = await screen.findByRole('list', { name: 'Plan steps' })
    const first = within(steps).getByRole('listitem', {
      name: 'Step 1: Add the manifests endpoint',
    })
    expect(within(first).getByText('manifestService')).toBeInTheDocument()
    expect(within(first).getByText('GET /manifests works')).toBeInTheDocument()
    expect(within(first).getByText('src/manifests.py')).toBeInTheDocument()
    expect(screen.getByText('Waiting for your approval')).toBeInTheDocument()
    expect(screen.getByText('Slow queries')).toBeInTheDocument()
  })

  it('cancels the planner', async () => {
    start(makeTask('1', 'Manifests', { ...base, planner_run_id: 'r1', active_run_ids: ['r1'] }))
    const planner = await screen.findByRole('region', { name: 'Planner' })
    await userEvent.click(within(planner).getByRole('button', { name: 'Cancel' }))
    expect(calls('POST', '/agents/runs/r1:cancel')).toHaveLength(1)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The last planner run gave no plan: cancelled',
    )
  })

  it('M3-D19: approving marks the plan approved (If-Match)', async () => {
    start(makeTask('1', 'Manifests', { ...base, status: 'planning', plan: makePlan(), version: 4 }))
    await userEvent.click(await screen.findByRole('button', { name: 'Approve plan' }))
    expect(await screen.findByText(/Approved ·/)).toBeInTheDocument()
    expect(calls('POST', '/tasks/1/plan:approve')[0]?.ifMatch).toBe('4')
    expect(screen.queryByRole('button', { name: 'Approve plan' })).not.toBeInTheDocument()
  })

  it('edits steps by keyboard: reorder, add, change the repo, save with ⌘Enter', async () => {
    start(
      makeTask('1', 'Manifests', {
        ...base,
        plan: makePlan({ approved_at: '2026-12-15T12:30:00Z' }),
        version: 3,
      }),
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    const form = screen.getByRole('form', { name: 'Edit plan' })
    expect(within(form).getByText(/approve again/)).toBeInTheDocument()

    await userEvent.click(within(form).getByRole('button', { name: 'Move step 2 up' }))
    expect(within(form).getByRole('textbox', { name: 'Step 1 title' })).toHaveValue(
      'Show it on the dashboard',
    )
    await userEvent.click(within(form).getByRole('button', { name: 'Add step' }))
    await userEvent.type(within(form).getByRole('textbox', { name: 'Step 3 title' }), 'Add tests')
    await userEvent.selectOptions(
      within(form).getByRole('combobox', { name: 'Step 3 repo' }),
      `${ROOT}/rating`,
    )
    await userEvent.type(
      within(form).getByRole('textbox', { name: 'Step 3 done when' }),
      'CI green',
    )
    await userEvent.click(within(form).getByRole('button', { name: 'Remove step 2' }))
    within(form).getByRole('textbox', { name: 'Step 1 title' }).focus()
    await userEvent.keyboard('{Control>}{Enter}{/Control}')

    await waitFor(() => expect(calls('PUT', '/tasks/1/plan')).toHaveLength(1))
    const [put] = calls('PUT', '/tasks/1/plan')
    expect(put?.ifMatch).toBe('3')
    expect(
      (
        put?.body as {
          steps: { title: string; repo_path: string; acceptance_criteria: string[] }[]
        }
      ).steps,
    ).toEqual([
      expect.objectContaining({ title: 'Show it on the dashboard', repo_path: `${ROOT}/rating` }),
      expect.objectContaining({
        title: 'Add tests',
        repo_path: `${ROOT}/rating`,
        acceptance_criteria: ['CI green'],
      }),
    ])
    expect(await screen.findByText('Waiting for your approval')).toBeInTheDocument()
    expect(screen.getByText(/Version 2 · edited by you/)).toBeInTheDocument()
  })

  it('a step needs a title before saving; Esc cancels', async () => {
    start(makeTask('1', 'Manifests', { ...base, plan: makePlan() }))
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    const title = screen.getByRole('textbox', { name: 'Step 1 title' })
    await userEvent.clear(title)
    expect(screen.getByRole('button', { name: 'Save plan' })).toBeDisabled()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('form', { name: 'Edit plan' })).not.toBeInTheDocument()
  })

  it('M3-D17: re-plans with my notes', async () => {
    start(makeTask('1', 'Manifests', { ...base, plan: makePlan() }))
    await userEvent.click(await screen.findByRole('button', { name: 'Re-plan with my notes' }))
    const form = screen.getByRole('form', { name: 'Re-plan' })
    await userEvent.type(within(form).getByRole('textbox'), 'Split step 1')
    await userEvent.click(within(form).getByRole('button', { name: 'Re-plan' }))
    expect(calls('POST', '/tasks/1:plan')[0]?.body).toEqual({ notes: 'Split step 1' })
    expect(await screen.findByText('Re-planning')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Edit' })).toBeDisabled()
  })

  it('S3.5: is locked once a step has started', async () => {
    const plan = makePlan({ approved_at: '2026-12-15T12:30:00Z' })
    const step = {
      n: 1,
      branch: 'wa/CET-88-1-x',
      start_point: null,
      status: 'running' as const,
      run_ids: ['r9'],
      run_id: 'r9',
      started_at: '2026-12-15T13:00:00Z',
      finished_at: null,
      cost_usd: 0,
      summary: null,
      reason: null,
    }
    start(makeTask('1', 'Manifests', { ...base, plan, steps: [step] }))
    const edit = await screen.findByRole('button', { name: 'Edit' })
    expect(edit).toBeDisabled()
    expect(edit).toHaveAttribute('title', 'A step has started: the plan can no longer change')
    expect(screen.getByRole('button', { name: 'Re-plan with my notes' })).toBeDisabled()
  })
})

describe('plan lines on cards', () => {
  it('says what the plan waits for', () => {
    const t = (extra: object) => statusLine(makeTask('1', 'x', { ...base, ...extra })).text
    expect(t({ planner_run_id: 'r1', active_run_ids: ['r1'] })).toBe('Planner running')
    expect(t({ plan: makePlan() })).toBe('Plan ready: approve')
    expect(t({ plan: makePlan({ approved_at: '2026-12-15T12:00:00Z' }), status: 'planning' })).toBe(
      'Plan approved',
    )
  })

  it('turns the form into the API request', () => {
    expect(
      toRequest({
        summary: 's',
        spec_md: '',
        criteria: 'a\n\n b ',
        risks: '',
        steps: [
          {
            key: 1,
            title: ' T ',
            description_md: '',
            criteria: '',
            repo_path: '/r',
            files: 'x.py\n',
          },
        ],
      }),
    ).toEqual({
      summary: 's',
      spec_md: '',
      acceptance_criteria: ['a', 'b'],
      risks: [],
      steps: [
        {
          title: 'T',
          description_md: '',
          acceptance_criteria: [],
          repo_path: '/r',
          files: ['x.py'],
        },
      ],
    })
  })
})
