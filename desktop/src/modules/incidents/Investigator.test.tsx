/** S6.3 (INC-FR-03, 04, 05): Investigate, the hypotheses with one root cause, the timeline. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import {
  fakeIncidents,
  hypothesis,
  investigation,
  investigatorRun,
  timelineEntry,
} from '@/test/fakeIncidents'
import { json } from '@/test/fakeReviews'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import { resetIncidentFilters } from './IncidentsPage'

let backend: ReturnType<typeof fakeIncidents>

beforeEach(() => {
  resetIncidentFilters()
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  backend = fakeIncidents([investigation(1, { title: 'Labels slow', status: 'investigating' })])
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(input, init)
      if (request.url.includes('/agents/runs/')) {
        return json({ items: [{ seq: 1, at: '2026-12-22T14:01:00Z', kind: 'message',
          payload: { text: 'Reading 4 signals' } }] }) // prettier-ignore
      }
      return (
        (await backend.fetch(request)) ?? json({ status: 'ok', version: '0.1.0', database: 'ok' })
      )
    }),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('the investigator (S6.3)', () => {
  it('INC-FR-03: Investigate with the suggested clone starts a run; Agents shows it and its log', async () => {
    backend.state.repos = {
      clones: [
        { path: '/p/label-service', name: 'label-service', base_branch: 'main', remote: null },
        { path: '/p/webhooks', name: 'webhooks', base_branch: 'main', remote: null },
      ],
      suggested: '/p/label-service',
      commit: 'a1c9e07',
    }
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i1')
    await user.click(await screen.findByRole('tab', { name: /^Signals/ }))
    const panel = await screen.findByRole('region', { name: 'Investigate' })
    const repo = within(panel).getByRole('combobox', { name: 'Repository' })
    await waitFor(() => expect(repo).toHaveValue('/p/label-service'))
    expect(panel).toHaveTextContent('At the deployed commit a1c9e07, read-only.')
    expect(panel).toHaveTextContent('sends the signals to Claude')
    await user.click(within(panel).getByRole('button', { name: 'Investigate' }))
    await waitFor(() =>
      expect(
        backend.state.calls.find((c) => c.path.endsWith('/runs') && c.method === 'POST')?.body,
      ).toEqual({
        repo_path: '/p/label-service',
      }),
    )
    expect(
      await screen.findByRole('tab', { name: /^Agents ?1$/, selected: true }),
    ).toBeInTheDocument()
    expect(
      await screen.findByRole('button', { name: 'incident-investigator · run 1' }),
    ).toHaveTextContent('Running')
    const log = await screen.findByRole('region', { name: 'Investigator log' })
    expect(await within(log).findByText('Reading 4 signals')).toBeInTheDocument()

    backend.state.runs.i1 = [
      investigatorRun(1, { status: 'finished', summary: 'Deploy #402.', cost_usd: 1.84,
        counts: { added: 3, timeline: 5 }, repo: 'label-service', commit: 'a1c9e07ffff',
        finished_at: '2026-12-22T14:07:00Z' }),
    ] // prettier-ignore
    const done = await screen.findByRole('button', { name: 'incident-investigator · run 1' })
    await within(done).findByText('Finished', {}, { timeout: 4000 })
    expect(done).toHaveTextContent('3 new hypotheses, 5 timeline entries')
    expect(done).toHaveTextContent('$1.84 · 7 min · read label-service at a1c9e07')
  })

  it('INC-FR-04: confirm, reject, edit, add and exactly one root cause', async () => {
    backend.state.hypotheses.i1 = [
      hypothesis(1, { statement: 'Deploy #402 removed the quote cache', confidence: 0.78,
        evidence: [{ text: 'error rate 0.2% → 3.1%', signal_id: null, url: null }],
        next_check: 'Compare rating calls' }),
      hypothesis(2, { statement: 'USPS slower since 10:30', confidence: 0.3, run: 2 }),
    ] // prettier-ignore
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i1')
    await user.click(await screen.findByRole('tab', { name: /^Hypotheses ?2$/ }))
    const list = await screen.findByRole('region', { name: 'Hypotheses' })
    const first = await within(list).findByRole('listitem', {
      name: 'Deploy #402 removed the quote cache',
    })
    expect(first).toHaveTextContent('Run 1')
    expect(within(first).getByRole('meter', { name: 'Confidence' })).toHaveAttribute(
      'aria-valuenow',
      '78',
    )
    expect(first).toHaveTextContent('Next check: Compare rating calls')

    await user.click(within(first).getByRole('button', { name: 'Mark root cause' }))
    const card = await screen.findByRole('region', { name: 'Root cause' })
    expect(within(card).getByRole('textbox', { name: 'Root cause' })).toHaveValue(
      'Deploy #402 removed the quote cache',
    )
    expect(await within(first).findByText('Root cause')).toBeInTheDocument()

    const second = within(list).getByRole('listitem', { name: 'USPS slower since 10:30' })
    await user.click(within(second).getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(backend.state.hypotheses.i1?.[1]?.status).toBe('rejected'))
    expect(await within(second).findByRole('button', { name: 'Undo reject' })).toBeInTheDocument()
    expect(within(second).queryByRole('button', { name: 'Mark root cause' })).toBeNull()

    await user.click(within(first).getByRole('button', { name: 'Edit' }))
    const editing = await screen.findByRole('dialog', { name: 'Edit hypothesis' })
    const next = within(editing).getByRole('textbox', { name: 'Next check' })
    await user.clear(next)
    await user.type(next, 'Count calls per purchase')
    await user.click(within(editing).getByRole('button', { name: 'Save' }))
    expect(await within(first).findByText(/Run 1 · edited/)).toBeInTheDocument()

    await user.click(within(list).getByRole('button', { name: 'Add my own' }))
    const adding = await screen.findByRole('dialog', { name: 'Add a hypothesis' })
    await user.type(
      within(adding).getByRole('textbox', { name: 'Statement' }),
      'Cache TTL too short',
    )
    await user.type(
      within(adding).getByRole('textbox', { name: 'Evidence (one per line)' }),
      'TTL 5 s',
    )
    await user.click(within(adding).getByRole('button', { name: 'Add hypothesis' }))
    const mine = await within(list).findByRole('listitem', { name: 'Cache TTL too short' })
    expect(mine).toHaveTextContent('Yours')
    expect(backend.state.calls.find((c) => c.method === 'POST' && c.path.endsWith('/hypotheses'))?.body).toEqual({
      statement: 'Cache TTL too short', confidence: 0.5, evidence: [{ text: 'TTL 5 s' }], next_check: '',
    }) // prettier-ignore
  })

  it('INC-FR-05: the timeline mixes who added what, and my notes', async () => {
    backend.state.timeline.i1 = [
      timelineEntry(1, { at: '2026-12-22T13:35:00Z', what: 'Deploy: #402 (a1c9e07)', kind: 'source' }),
      timelineEntry(2, { at: '2026-12-22T13:50:00Z', what: 'Status: Open → Investigating', kind: 'status' }),
      timelineEntry(3, { at: '2026-12-22T14:05:00Z', what: 'Found the deploy correlation', kind: 'agent', run: 1 }),
    ] // prettier-ignore
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i1')
    await user.click(await screen.findByRole('tab', { name: 'Timeline' }))
    const timeline = await screen.findByRole('list', { name: 'Timeline' })
    const entries = await within(timeline).findAllByRole('listitem')
    expect(entries.map((e) => e.textContent)).toEqual([
      expect.stringContaining('From a source:Deploy: #402 (a1c9e07)'),
      expect.stringContaining('Status:Status: Open → Investigating'),
      expect.stringContaining('Investigator:Found the deploy correlation · run 1'),
    ])
    await user.type(screen.getByRole('textbox', { name: 'Add a note' }), 'Rolled back #402{Enter}')
    const note = await within(timeline).findByText('Rolled back #402')
    const item = note.closest('li') as HTMLElement
    await user.click(within(item).getByRole('button', { name: 'Remove note Rolled back #402' }))
    await waitFor(() => expect(within(timeline).queryByText('Rolled back #402')).toBeNull())
    expect(within(timeline).queryByRole('button', { name: /Remove note Found/ })).toBeNull() // only my notes
  })
})
