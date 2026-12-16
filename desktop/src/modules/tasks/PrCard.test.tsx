import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeTasks, jira, makePlan, makeTask, ROOT } from '@/test/fakeTasks'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { StepRun, Task } from './api'
import { statusLine } from './format'

let backend: ReturnType<typeof fakeTasks>

const PLAN = makePlan({
  approved_at: '2026-12-15T12:30:00Z',
  steps: [
    {
      n: 1,
      title: 'Key the rate cache',
      description_md: '',
      acceptance_criteria: [],
      repo_path: `${ROOT}/rating`,
      files: [],
    },
  ],
})

const PR = {
  status: 'proposed' as const,
  title: 'feat(rating): key the cache (CET-102)',
  body: '## What\nKeys include carrier.',
  head: 'wa/CET-102-1-key-the-rate-cache',
  base: 'main',
  diff_stat: ' rating/cache/keys.py | 12 ++++++------',
  commits: [{ sha: 'abc1234def', subject: 'feat: key by carrier' }],
  number: null,
  url: null,
  error: null,
  opened_at: null,
  rewritten: false,
}

const done = (pr: StepRun['pr']): StepRun => ({
  n: 1,
  branch: 'wa/CET-102-1-key-the-rate-cache',
  start_point: null,
  status: 'done',
  run_ids: ['r1'],
  run_id: 'r1',
  started_at: '2026-12-15T13:00:00Z',
  finished_at: '2026-12-15T13:12:00Z',
  cost_usd: 0.71,
  summary: 'Keyed the cache',
  reason: null,
  pr,
})

function task(pr: StepRun['pr']): Task {
  return makeTask('1', 'Rate cache', {
    jira: jira('CET-102'),
    repos: [{ path: `${ROOT}/rating`, name: 'rating', base_branch: 'main' }],
    status: 'in_progress',
    plan: PLAN,
    steps: [done(pr)],
  })
}

function start(t: Task, url = `/tasks/${t.id}?tab=progress`) {
  backend = fakeTasks([t])
  vi.stubGlobal('fetch', backend.fetch)
  return renderShell([featureModule], url)
}

const calls = (suffix: string) => backend.state.calls.filter((c) => c.path.endsWith(suffix))

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})
afterEach(() => vi.unstubAllGlobals())

describe('draft PR card (TSK-FR-06, M3-D28/D29)', () => {
  it('shows what will be opened, lets me edit it, and opens it on approval', async () => {
    start(task(PR))
    const card = await screen.findByRole('region', { name: 'Draft PR for step 1' })
    expect(within(card).getByText('Open a draft PR?')).toBeInTheDocument()
    expect(within(card).getByText('wa/CET-102-1-key-the-rate-cache → main')).toBeInTheDocument()
    expect(within(card).getByText(/1 commit/)).toBeInTheDocument()
    expect(within(card).getByText('feat: key by carrier')).toBeInTheDocument()

    const title = within(card).getByRole('textbox', { name: 'PR title' })
    await userEvent.clear(title)
    await userEvent.type(title, 'feat: keys by carrier')
    await userEvent.click(within(card).getByRole('button', { name: 'Approve and open draft PR' }))

    expect(calls('/steps/1/pr:open')[0]?.body).toEqual({
      title: 'feat: keys by carrier',
      body: PR.body,
    })
    const steps = screen.getByRole('region', { name: 'Plan steps' })
    const link = await within(steps).findByRole('link', { name: /^#\d+$/ })
    expect(link).toHaveAttribute('href', expect.stringContaining('/pull/'))
    expect(screen.queryByRole('region', { name: 'Draft PR for step 1' })).not.toBeInTheDocument()
  })

  it("a stacked PR waits for the previous step's PR", async () => {
    const t = task(PR)
    const second = {
      ...done({ ...PR, head: 'wa/CET-102-2-warm', base: PR.head }),
      n: 2,
      branch: 'wa/CET-102-2-warm',
      start_point: PR.head,
    }
    const warm = {
      n: 2,
      title: 'Warm',
      description_md: '',
      acceptance_criteria: [],
      repo_path: `${ROOT}/rating`,
      files: [],
    }
    const plan = { ...PLAN, steps: [...PLAN.steps, warm] }
    start({ ...t, plan, steps: [...t.steps, second] })
    const card = await screen.findByRole('region', { name: 'Draft PR for step 2' })
    expect(within(card).getByText(/Open step 1's PR first/)).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Approve and open draft PR' })).toBeDisabled()
  })

  it('Not now hides it and leaves Open PR', async () => {
    start(task(PR))
    const card = await screen.findByRole('region', { name: 'Draft PR for step 1' })
    await userEvent.click(within(card).getByRole('button', { name: 'Not now' }))
    const again = await screen.findByRole('button', { name: 'Open PR' })
    await userEvent.click(again)
    expect(calls('/steps/1/pr:propose')).toHaveLength(1)
    expect(await screen.findByRole('region', { name: 'Draft PR for step 1' })).toBeInTheDocument()
  })

  it('a failure says why and offers Try again', async () => {
    start(task(PR))
    backend.state.prFails = 'git push failed: rejected'
    const card = await screen.findByRole('region', { name: 'Draft PR for step 1' })
    await userEvent.click(within(card).getByRole('button', { name: 'Approve and open draft PR' }))
    const failed = await screen.findByRole('region', { name: 'Draft PR for step 1' })
    expect(await within(failed).findByText('git push failed: rejected')).toBeInTheDocument()
    expect(within(failed).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('lists PRs first and step summaries under Outcomes', async () => {
    const opened = { ...PR, status: 'open' as const, number: 41, url: 'https://x/pull/41' }
    const t = {
      ...task(opened),
      outcomes: [
        {
          id: 's',
          kind: 'summary' as const,
          title: 'Step 1 · Key the rate cache',
          url: null,
          content_md: 'Keyed the cache',
          source: 'agent' as const,
          run_id: 'r1',
          step: 1,
          created_at: '2026-12-15T13:12:00Z',
        },
        {
          id: 'p',
          kind: 'pull_request' as const,
          title: '#41 feat: keys',
          url: 'https://x/pull/41',
          content_md: null,
          source: 'agent' as const,
          run_id: 'r1',
          step: 1,
          created_at: '2026-12-15T13:13:00Z',
        },
      ],
    }
    start(t, `/tasks/${t.id}?tab=outcomes`)
    const list = await screen.findByRole('list', { name: 'Outcomes' })
    const items = within(list).getAllByRole('listitem')
    expect(items[0]).toHaveTextContent('#41 feat: keys')
    expect(items[0]).toHaveTextContent('wa/CET-102-1-key-the-rate-cache → main')
    expect(items[0]).toHaveTextContent('Draft')
    expect(items[0]).toHaveTextContent('Step 1 · From an agent')
    expect(items[1]).toHaveTextContent('Step 1 · Key the rate cache')
  })
})

describe('PR ready elsewhere', () => {
  it('shows on the card line', () => {
    expect(statusLine(task(PR))).toEqual({ text: 'Step 1 of 1 · PR ready', tone: 'attention' })
  })
})
