import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makePlan, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { PullRequest, StepRun, Task } from './api'
import { statusLine } from './format'

let backend: ReturnType<typeof fakeTasks>

const step = (n: number, title: string) => ({
  n,
  title,
  description_md: '',
  acceptance_criteria: [],
  repo_path: `${ROOT}/rating`,
  files: [],
})
const PLAN = makePlan({
  approved_at: '2026-12-15T12:30:00Z',
  steps: [step(1, 'Key the cache'), step(2, 'Warm the cache')],
})

const sync = (extra: Partial<NonNullable<PullRequest['sync']>> = {}) => ({
  state: 'open' as const,
  ci: 'passing' as const,
  review: 'review_required' as const,
  base: 'main',
  synced_at: '2026-12-16T12:00:00Z',
  merged_at: null,
  ...extra,
})

const pr = (n: number, extra: Partial<PullRequest> = {}): PullRequest => ({
  status: 'open',
  title: `PR for step ${n}`,
  body: '',
  head: `wa/CET-102-${n}-x`,
  base: n === 1 ? 'main' : 'wa/CET-102-1-x',
  diff_stat: '',
  commits: [],
  number: 40 + n,
  url: `https://github.com/goshippo/rating/pull/${40 + n}`,
  error: null,
  opened_at: '2026-12-16T11:00:00Z',
  rewritten: false,
  sync: sync({ base: n === 1 ? 'main' : 'wa/CET-102-1-x' }),
  ...extra,
})

const run = (n: number, p: PullRequest | null): StepRun => ({
  n,
  branch: `wa/CET-102-${n}-x`,
  start_point: n === 1 ? null : 'wa/CET-102-1-x',
  status: 'done',
  run_ids: [`r${n}`],
  run_id: `r${n}`,
  started_at: '2026-12-16T10:00:00Z',
  finished_at: '2026-12-16T10:10:00Z',
  cost_usd: 0.5,
  summary: null,
  reason: null,
  pr: p,
})

function task(extra: Partial<Task> = {}): Task {
  return makeTask('1', 'Rate cache', {
    jira: jira('CET-102'),
    repos: [{ path: `${ROOT}/rating`, name: 'rating', base_branch: 'main' }],
    status: 'in_review',
    plan: PLAN,
    steps: [run(1, pr(1)), run(2, pr(2))],
    prs_synced_at: new Date().toISOString(),
    ...extra,
  })
}

function start(t: Task, tab = 'progress') {
  backend = fakeTasks([t])
  vi.stubGlobal('fetch', backend.fetch)
  return renderShell([featureModule], `/tasks/${t.id}?tab=${tab}`)
}

const calls = (suffix: string) => backend.state.calls.filter((c) => c.path.endsWith(suffix))

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})
afterEach(() => vi.unstubAllGlobals())

describe('PR sync (M3-D4)', () => {
  it('shows CI and review on each PR, and Refresh reads them again', async () => {
    const t = task({
      steps: [
        run(1, pr(1, { sync: sync({ ci: 'failing', review: 'changes_requested' }) })),
        run(2, pr(2, { sync: sync({ state: 'merged', base: 'wa/CET-102-1-x' }) })),
      ],
    })
    start(t)
    const one = await screen.findByRole('listitem', { name: 'Step 1' })
    expect(within(one).getByText('CI failing')).toBeInTheDocument()
    expect(within(one).getByText('Changes requested')).toBeInTheDocument()
    const two = screen.getByRole('listitem', { name: 'Step 2' })
    expect(within(two).getByText('Merged')).toBeInTheDocument()
    expect(within(two).queryByRole('button', { name: 'Push new commits' })).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(calls('/tasks/1/prs:sync')).toHaveLength(1)
  })

  it('reads them when the task opens if the last check is old, and says why it failed', async () => {
    start(task({ prs_synced_at: '2026-12-01T00:00:00Z', prs_sync_error: 'GitHub said no' }))
    expect(await screen.findByText(/couldn't reach GitHub: GitHub said no/)).toBeInTheDocument()
    await waitFor(() => expect(calls('/tasks/1/prs:sync')).toHaveLength(1))
  })

  it('says it on the card line', () => {
    const t = task({ steps: [run(1, pr(1, { sync: sync({ ci: 'failing' }) }))] })
    expect(statusLine(t)).toEqual({ text: 'Step 1 of 2 · CI failing', tone: 'attention' })
  })
})

describe('after a merge (M3-D32, M3-D33)', () => {
  it('asks to retarget, then offers the rebase', async () => {
    start(task({ retarget_steps: [2] }))
    const card = await screen.findByRole('region', { name: 'Retarget PR for step 2' })
    expect(within(card).getByText('Retarget #42 to main?')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Approve retarget' }))
    expect(calls('/steps/2/pr:retarget')).toHaveLength(1)

    const rebase = await screen.findByRole('button', { name: 'Rebase onto main' })
    await userEvent.click(rebase)
    expect(calls('/steps/2:rebase')).toHaveLength(1)
  })

  it('a rebased branch is force-pushed only after its own card', async () => {
    start(task({ steps: [run(1, pr(1)), run(2, pr(2, { status: 'proposed', rewritten: true }))] }))
    const card = await screen.findByRole('region', { name: 'Draft PR for step 2' })
    expect(within(card).getByText('Force-push the rebased branch to #42?')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Approve force-push to #42' }))
    expect(calls('/steps/2/pr:open')).toHaveLength(1)
  })
})

describe('done and cleanup (M3-D5, TSK-FR-14)', () => {
  it('All PRs merged suggests done; Mark done then asks about the worktrees', async () => {
    start(task({ done_suggested: true, cleanup_branches: ['wa/CET-102-1-x'] }))
    const hint = await screen.findByRole('region', { name: 'All PRs merged' })
    await userEvent.click(within(hint).getByRole('button', { name: 'Mark done' }))
    expect(calls('/tasks/1:status')[0]?.body).toEqual({ status: 'done' })

    const dialog = await screen.findByRole('dialog', { name: 'Clean up this task?' })
    expect(within(dialog).getByText(/worktrees of 2 steps and 1 merged branch/)).toBeInTheDocument()
    expect(within(dialog).getByText('wa/CET-102-1-x')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    expect(calls('/tasks/1:cleanup')).toHaveLength(1)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('Not yet hides the hint; Keep leaves a Clean up button', async () => {
    start(task({ done_suggested: true }))
    const hint = await screen.findByRole('region', { name: 'All PRs merged' })
    await userEvent.click(within(hint).getByRole('button', { name: 'Not yet' }))
    expect(calls('/tasks/1:dismiss-done')).toHaveLength(1)
    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'All PRs merged' })).not.toBeInTheDocument(),
    )
  })

  it('a done task that was not cleaned up offers it', async () => {
    start(task({ status: 'done' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Clean up' }))
    const dialog = await screen.findByRole('dialog', { name: 'Clean up this task?' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Keep' }))
    expect(calls('/tasks/1:cleanup')).toHaveLength(0)
  })
})
