/** S6.5 (INC-FR-06): Write a failing test, and the reproducer's result on Agents. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeIncidents, hypothesis, investigation, investigatorRun } from '@/test/fakeIncidents'
import { json } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { resetIncidentFilters } from './IncidentsPage'

let backend: ReturnType<typeof fakeIncidents>
const FAILURE = 'AssertionError: rating.quote called 3 times, expected 1'

beforeEach(() => {
  resetIncidentFilters()
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  backend = fakeIncidents([
    investigation(12, {
      title: 'Labels slow',
      status: 'investigating',
      root_cause_md: 'Deploy #402 removed the quote cache',
      root_cause: 'Deploy #402 removed the quote cache',
    }),
  ])
  backend.state.repos = {
    clones: [
      { path: '/p/webhooks', name: 'webhooks', base_branch: 'main', remote: null },
      { path: '/p/label-service', name: 'label-service', base_branch: 'main', remote: null },
    ],
    suggested: null,
    commit: null,
  }
  backend.state.runs['i12'] = [
    investigatorRun(1, {
      status: 'finished',
      repo: 'label-service',
      commit: 'a1c9e07' + '0'.repeat(33),
      finished_at: '2026-12-22T14:05:00Z',
    }),
  ]
  backend.state.hypotheses['i12'] = [hypothesis(1, { statement: 'USPS is slower since 10:30' })]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(input, init)
      if (request.url.includes('/agents/runs/')) return json({ items: [] })
      return (
        (await backend.fetch(request)) ?? json({ status: 'ok', version: '0.1.0', database: 'ok' })
      )
    }),
  )
})

afterEach(() => vi.unstubAllGlobals())

const posted = () =>
  backend.state.calls.filter((c) => c.method === 'POST' && c.path.endsWith('/repro-runs'))

describe('the bug reproducer (S6.5)', () => {
  it('Q1: from the root cause, defaults to the clone and commit the investigator read', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i12')
    await user.click(await screen.findByRole('tab', { name: /^Hypotheses/ }))
    const card = await screen.findByRole('region', { name: 'Root cause' })
    await user.click(within(card).getByRole('button', { name: 'Write a failing test' }))
    const dialog = await screen.findByRole('dialog', { name: 'Write a failing test' })
    const repo = within(dialog).getByRole('combobox', { name: 'Repository' })
    await waitFor(() => expect(repo).toHaveValue('/p/label-service'))
    expect(dialog).toHaveTextContent('From commit a1c9e07, on a new local branch wa/inv-12-repro')
    expect(dialog).toHaveTextContent('nothing is pushed')
    await user.click(within(dialog).getByRole('button', { name: 'Write the test' }))
    await waitFor(() =>
      expect(posted()[0]?.body).toEqual({
        repo_path: '/p/label-service',
        commit: 'a1c9e07' + '0'.repeat(33),
        hypothesis_id: null,
      }),
    )
    // it moves to Agents, where the run shows; the button is off while it writes
    await screen.findByRole('button', {
      name: 'bug-reproducer · a failing test for the root cause',
    })
    await user.click(screen.getByRole('tab', { name: /^Hypotheses/ }))
    expect(
      within(await screen.findByRole('region', { name: 'Root cause' })).getByRole('button', {
        name: 'Writing a test…',
      }),
    ).toBeDisabled()
  })

  it('a hypothesis gets its own Write a failing test', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i12')
    await user.click(await screen.findByRole('tab', { name: /^Hypotheses/ }))
    const card = await screen.findByRole('listitem', { name: 'USPS is slower since 10:30' })
    await user.click(within(card).getByRole('button', { name: 'Write a failing test' }))
    const dialog = await screen.findByRole('dialog', { name: 'Write a failing test' })
    expect(dialog).toHaveTextContent('fails because of “USPS is slower since 10:30”')
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Repository' }), [
      '/p/webhooks',
    ])
    expect(dialog).toHaveTextContent('From its default branch')
    await user.click(within(dialog).getByRole('button', { name: 'Write the test' }))
    await waitFor(() =>
      expect(posted()[0]?.body).toEqual({
        repo_path: '/p/webhooks',
        commit: null,
        hypothesis_id: 'h1',
      }),
    )
  })

  it('INC-FR-06: Agents shows the verdict, branch, commit, Not pushed and the output', async () => {
    backend.state.runs['i12']?.unshift(
      investigatorRun(2, {
        number: 1,
        profile: 'reproducer',
        status: 'finished',
        branch: 'wa/inv-12-repro',
        commit: '5e0b9d1' + '0'.repeat(33),
        cost_usd: 1.12,
        started_at: '2026-12-22T14:10:00Z',
        finished_at: '2026-12-22T14:16:00Z',
        repro: {
          test_path: 'tests/labels/test_purchase_quotes.py',
          test_name: 'test_purchase_quotes_once',
          test_command: 'pytest tests/labels/test_purchase_quotes.py -q',
          failure: FAILURE,
          why: 'Without the cache each purchase quotes again.',
          verdict: 'fails_as_expected',
          output: `F\n${FAILURE}\n1 failed in 0.84s`,
        },
      }),
    )
    renderShell([featureModule], '/incidents/i12')
    expect(
      await screen.findByText('1 investigator run, 1 failing test · $1.12'),
    ).toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(screen.getByRole('tab', { name: /^Agents/ }))
    const card = await screen.findByRole('button', {
      name: 'bug-reproducer · a failing test for the root cause',
    })
    expect(card).toHaveTextContent('Test fails as expected')
    expect(card).toHaveTextContent('Branch wa/inv-12-repro')
    expect(card).toHaveTextContent('Commit 5e0b9d1')
    expect(card).toHaveTextContent('Not pushed')
    expect(card).toHaveTextContent(
      'Added tests/labels/test_purchase_quotes.py::test_purchase_quotes_once',
    )
    expect(within(card).getByLabelText('Test output')).toHaveTextContent(
      '$ pytest tests/labels/test_purchase_quotes.py -q',
    )
    expect(await screen.findByRole('region', { name: 'Reproducer log' })).toHaveTextContent(
      'Nothing is pushed.',
    )
  })
})
