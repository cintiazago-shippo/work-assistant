/** S6.4 (INC-FR-07, F2 "Resolving"): the status menu, Resolve, the fix task and its hint. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { fakeIncidents, investigation } from '@/test/fakeIncidents'
import { json } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { resetIncidentFilters } from './IncidentsPage'

let backend: ReturnType<typeof fakeIncidents>

function setup(over: Parameters<typeof investigation>[1] = {}) {
  backend = fakeIncidents([investigation(1, { title: 'Labels slow', ...over })])
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(input, init)
      return (
        (await backend.fetch(request)) ?? json({ status: 'ok', version: '0.1.0', database: 'ok' })
      )
    }),
  )
}

beforeEach(() => {
  resetIncidentFilters()
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
})

afterEach(() => vi.unstubAllGlobals())

const calls = (suffix: string) =>
  backend.state.calls.filter((c) => c.method === 'POST' && c.path.endsWith(suffix))

describe('status, resolve, fix task (S6.4)', () => {
  it('the status menu offers the allowed moves; Resolve… asks for the root cause', async () => {
    setup({ status: 'investigating', root_cause_md: 'Deploy #402 removed the cache' })
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i1')
    const menu = await screen.findByRole('combobox', { name: 'Status' })
    expect(
      within(menu)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['Investigating', 'Open', 'Mitigated', 'Resolve…'])
    await user.selectOptions(menu, 'resolved')
    const dialog = await screen.findByRole('dialog', { name: 'Resolve #1' })
    const text = within(dialog).getByRole('textbox', { name: 'Root cause text' })
    expect(text).toHaveValue('Deploy #402 removed the cache') // prefilled
    await user.click(within(dialog).getByRole('radio', { name: 'Root cause unknown' }))
    await user.click(within(dialog).getByRole('button', { name: 'Resolve' }))
    await waitFor(() =>
      expect(calls(':resolve')[0]?.body).toEqual({ root_cause_md: null, unknown: true }),
    )
    await waitFor(() =>
      expect(
        within(screen.getByRole('combobox', { name: 'Status' }))
          .getAllByRole('option')
          .map((o) => o.textContent),
      ).toEqual(['Resolved', 'Reopen (investigating)', 'Close']),
    )
  })

  it('INC-FR-07: Create fix task once there is a root cause; then it links to the task', async () => {
    setup({ status: 'investigating', root_cause_md: 'Cache removed', root_cause: 'Cache removed' })
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i1')
    await user.click(await screen.findByRole('button', { name: 'Create fix task' }))
    const link = await screen.findByRole('link', { name: 'Fix task: Fix: Labels slow' })
    expect(link).toHaveAttribute('href', '/tasks/task-1')
    expect(calls('/fix-task')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Create fix task' })).toBeNull()
  })

  it('INC-FR-07: no Create fix task without a known root cause', async () => {
    setup({ status: 'resolved', root_cause_unknown: true, root_cause: 'Unknown' })
    renderShell([featureModule], '/incidents/i1')
    await screen.findByRole('combobox', { name: 'Status' })
    expect(screen.queryByRole('button', { name: 'Create fix task' })).toBeNull()
  })

  it('P4: when the fix task is done, a hint offers to resolve (never resolves itself)', async () => {
    setup({
      status: 'investigating',
      root_cause_md: 'Cache removed',
      fix_task_id: 'task-1',
      fix_task_title: 'Fix: Labels slow',
      fix_task_done: true,
    })
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i1')
    const hint = await screen.findByRole('status')
    expect(hint).toHaveTextContent('The fix task is done — resolve?')
    expect(calls(':resolve')).toHaveLength(0)
    await user.click(within(hint).getByRole('button', { name: 'Resolve…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Resolve #1' })
    await user.click(within(dialog).getByRole('button', { name: 'Resolve' }))
    await waitFor(() =>
      expect(calls(':resolve')[0]?.body).toEqual({
        root_cause_md: 'Cache removed',
        unknown: false,
      }),
    )
  })

  it('P6: the list shows the fix task', async () => {
    setup({ fix_task_id: 'task-1', fix_task_title: 'Fix: Labels slow' })
    renderShell([featureModule], '/incidents')
    const row = await screen.findByRole('row', { name: 'Labels slow' })
    expect(within(row).getByRole('link', { name: 'Fix: Labels slow' })).toHaveAttribute(
      'href',
      '/tasks/task-1',
    )
  })
})
