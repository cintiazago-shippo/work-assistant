import { focusManager } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makePlan, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { Task } from './api'
import { statusLine } from './format'

let backend: ReturnType<typeof fakeTasks>

const REPOS = [{ path: `${ROOT}/rating`, name: 'rating', base_branch: 'main' }]
const PLAN = makePlan({
  approved_at: '2026-12-15T12:30:00Z',
  acceptance_criteria: ['Keys include carrier', 'Warm-up under 30 s'],
  steps: [
    {
      n: 1,
      title: 'Key the rate cache',
      description_md: '',
      acceptance_criteria: [],
      repo_path: `${ROOT}/rating`,
      files: [],
    },
    {
      n: 2,
      title: 'Warm the cache',
      description_md: '',
      acceptance_criteria: [],
      repo_path: `${ROOT}/rating`,
      files: [],
    },
  ],
})

function start(task: Task) {
  backend = fakeTasks([task])
  vi.stubGlobal('fetch', backend.fetch)
  return renderShell([featureModule], `/tasks/${task.id}?tab=progress`)
}

const calls = (method: string, suffix: string) =>
  backend.state.calls.filter((c) => c.method === method && c.path.endsWith(suffix))

/** Stands in for the live event that refetches the task. */
function refetch() {
  act(() => {
    focusManager.setFocused(false)
    focusManager.setFocused(true)
  })
}

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})
afterEach(() => vi.unstubAllGlobals())

const base = { jira: jira('CET-102'), repos: REPOS, status: 'planning' as const }

describe('Progress tab (TSK-FR-05, S3.5)', () => {
  it('waits for an approved plan', async () => {
    start(makeTask('1', 'Rate cache', { ...base, plan: { ...PLAN, approved_at: null } }))
    expect(await screen.findByText('Approve the plan to start')).toBeInTheDocument()
  })

  it('M3-D24: Start all runs step 1, step 2 waits, then starts from step 1', async () => {
    start(makeTask('1', 'Rate cache', { ...base, plan: PLAN }))
    const steps = await screen.findByRole('region', { name: 'Plan steps' })
    const two = within(steps).getByRole('listitem', { name: 'Step 2' })
    expect(within(two).getByText("Starts from step 1 once it's done")).toBeInTheDocument()
    expect(within(two).getByRole('button', { name: 'Start' })).toBeDisabled()

    await userEvent.click(within(steps).getByRole('button', { name: 'Start all' }))
    expect(calls('POST', '/tasks/1/steps:start-all')[0]?.body).toEqual({})

    const one = await within(steps).findByRole('listitem', { name: 'Step 1' })
    expect(await within(one).findByText('Running')).toBeInTheDocument()
    expect(within(one).getByText(/wa\/CET-102-1-key-the-rate → main/)).toBeInTheDocument()
    expect(within(steps).getByRole('listitem', { name: 'Step 2' })).toHaveTextContent('Queued')
    expect(screen.getByRole('button', { name: 'Stop after this step' })).toBeInTheDocument()

    // The right panel follows the running step live.
    const panel = await screen.findByRole('region', { name: 'Step 1 agent' })
    expect(within(panel).getByText('Step 1 · implementer')).toBeInTheDocument()
    const log = await within(panel).findByRole('list', { name: 'Agent log' })
    expect(within(log).getByText('› Bash git log -5')).toBeInTheDocument()
    expect(within(log).queryByText(/Instructions:/)).not.toBeInTheDocument()
    expect(within(panel).getByText('$0.64 of $5')).toBeInTheDocument()

    backend.finishStep('1', 1, 'done', 'Keyed the cache')
    refetch()
    expect(await within(steps).findByText('Keyed the cache')).toBeInTheDocument()
    const second = within(steps).getByRole('listitem', { name: 'Step 2' })
    await waitFor(() => expect(second).toHaveTextContent('Running'))
    expect(second).toHaveTextContent('wa/CET-102-2-warm-the-cache → wa/CET-102-1-key-the-rate')
  })

  it('a failed step can run again, and stop clears the queue', async () => {
    start(makeTask('1', 'Rate cache', { ...base, plan: PLAN }))
    const steps = await screen.findByRole('region', { name: 'Plan steps' })
    await userEvent.click(within(steps).getByRole('button', { name: 'Start all' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Stop after this step' }))
    expect(calls('POST', '/tasks/1/steps:stop-queue')).toHaveLength(1)

    backend.finishStep('1', 1, 'failed', 'tests fail')
    refetch()
    const one = within(steps).getByRole('listitem', { name: 'Step 1' })
    expect(await within(one).findByText('tests fail')).toBeInTheDocument()
    expect(within(one).getByText('Failed')).toBeInTheDocument()
    await userEvent.click(within(one).getByRole('button', { name: 'Run again' }))
    expect(calls('POST', '/tasks/1/steps/1:start')).toHaveLength(1)
  })

  it('TSK-FR-08: follow-ups and approvals in the panel', async () => {
    start(makeTask('1', 'Rate cache', { ...base, plan: PLAN }))
    const steps = await screen.findByRole('region', { name: 'Plan steps' })
    const runId = `r${backend.state.nextId}` // the run the fake starts next
    backend.state.approvals.set(runId, [
      {
        id: 'a1',
        action: 'shell command',
        reason: 'npm install',
        tool: 'Bash',
        detail: 'npm install left-pad',
        requested_at: '2026-12-15T13:00:00Z',
        decision: null,
        note: null,
        decided_at: null,
      },
    ])
    const one = within(steps).getByRole('listitem', { name: 'Step 1' })
    await userEvent.click(within(one).getByRole('button', { name: 'Start' }))

    const panel = await screen.findByRole('region', { name: 'Step 1 agent' })
    const card = await within(panel).findByRole('group', { name: 'Approval: shell command' })
    expect(within(card).getByText('npm install left-pad')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Approve' }))
    expect(calls('POST', `/agents/runs/${runId}/approvals/a1:answer`)[0]?.body).toEqual({
      approved: true,
    })

    await userEvent.type(
      within(panel).getByRole('textbox', { name: 'Follow-up' }),
      'Also the empty cache{Enter}',
    )
    expect(calls('POST', '/tasks/1/steps/1:follow-up')[0]?.body).toEqual({
      text: 'Also the empty cache',
    })
    await waitFor(() => expect(within(panel).getByRole('textbox')).toHaveValue(''))
  })

  it('ticks acceptance criteria', async () => {
    start(makeTask('1', 'Rate cache', { ...base, plan: PLAN }))
    const list = await screen.findByRole('region', { name: 'Acceptance criteria' })
    await userEvent.click(within(list).getByRole('checkbox', { name: 'Warm-up under 30 s' }))
    expect(calls('PUT', '/tasks/1/plan/criteria/1')[0]?.body).toEqual({ checked: true })
    await waitFor(() =>
      expect(within(list).getByRole('checkbox', { name: 'Warm-up under 30 s' })).toBeChecked(),
    )
  })
})

describe('step lines on the board and the dashboard', () => {
  const step = (n: number, status: Task['steps'][number]['status']) => ({
    n,
    branch: `wa/x-${n}`,
    start_point: null,
    status,
    run_ids: ['r'],
    run_id: 'r',
    started_at: '2026-12-15T12:00:00Z',
    finished_at: null,
    cost_usd: 0,
    summary: null,
    reason: null,
  })
  const task = (steps: Task['steps']) =>
    makeTask('1', 'x', { ...base, status: 'in_progress', plan: PLAN, steps })

  it('says which step is on and how', () => {
    expect(statusLine(task([step(1, 'done'), step(2, 'running')]))).toEqual({
      text: 'Step 2 of 2 · running',
      tone: 'active',
    })
    expect(statusLine(task([step(1, 'waiting')])).text).toBe('Step 1 of 2 · waiting for you')
    expect(statusLine(task([step(1, 'failed')])).tone).toBe('attention')
    expect(statusLine(task([step(1, 'done'), step(2, 'done')])).text).toBe('All 2 steps done')
  })
})
