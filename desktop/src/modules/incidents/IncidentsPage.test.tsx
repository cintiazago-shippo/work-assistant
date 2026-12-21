/** Incidents (F2 INC-FR-01, S6.1): list, filters, New investigation, the Overview. */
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

beforeEach(() => {
  resetIncidentFilters()
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  backend = fakeIncidents([
    investigation(2, {
      title: 'Label purchase p95 above 4 s',
      kind: 'incident',
      severity: 'SEV2',
      status: 'mitigated',
      sources: [
        {
          system: 'incidentio',
          key: '221',
          url: 'https://app.incident.io/shippo/incidents/221',
          label: 'incident.io 221',
          detail: '',
        },
      ],
    }),
    investigation(1, {
      title: 'Batch export misses a page',
      severity: 'SEV4',
      status: 'resolved',
      root_cause: 'Unknown',
    }),
  ])
  vi.stubGlobal(
    'fetch',
    async (request: Request) =>
      (await backend.fetch(request)) ?? json({ status: 'ok', version: '0.1.0', database: 'ok' }),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

const table = () => screen.findByRole('table', { name: 'Investigations' })

describe('Incidents (S6.1)', () => {
  it('INC-FR-01: lists investigations with severity, source, status and root cause; filters', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents')
    const row = within(await table()).getByRole('row', { name: 'Label purchase p95 above 4 s' })
    expect(row).toHaveTextContent('SEV-2')
    expect(row).toHaveTextContent('#2 · Incident · incident.io 221')
    expect(row).toHaveTextContent('Mitigated')
    expect(
      within(await table()).getByRole('row', { name: 'Batch export misses a page' }),
    ).toHaveTextContent('Unknown')

    await user.selectOptions(screen.getByRole('combobox', { name: 'Kind' }), 'incident')
    await waitFor(() =>
      expect(
        within(screen.getByRole('table')).queryByRole('row', {
          name: 'Batch export misses a page',
        }),
      ).toBeNull(),
    )
    expect(backend.state.calls.at(-1)?.query).toContain('kind=incident')
  })

  it('opens an investigation from an incident.io link; the dialog recognises it', async () => {
    const user = userEvent.setup()
    const { router } = renderShell([featureModule], '/incidents')
    await table()
    await user.keyboard('{Meta>}n{/Meta}')
    const dialog = await screen.findByRole('dialog', { name: 'New investigation' })
    const open = within(dialog).getByRole('button', { name: 'Open investigation' })
    await user.type(within(dialog).getByRole('textbox', { name: 'Link or key' }), 'hello')
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Not a Jira key')
    await user.clear(within(dialog).getByRole('textbox', { name: 'Link or key' }))
    await user.type(
      within(dialog).getByRole('textbox', { name: 'Link or key' }),
      'https://app.incident.io/shippo/incidents/230',
    )
    expect(await within(dialog).findByText('incident.io 230')).toBeInTheDocument()
    expect(within(dialog).getByRole('combobox', { name: 'Kind' })).toHaveValue('incident')
    expect(open).toBeDisabled() // a title is needed
    await user.type(within(dialog).getByRole('textbox', { name: 'Title' }), 'Webhooks delayed')
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Severity' }), 'SEV1')
    await user.click(open)
    await waitFor(() => expect(router.state.location.pathname).toBe('/incidents/i3'))
    expect(
      backend.state.calls.find((c) => c.method === 'POST' && c.path === '/api/v1/incidents')?.body,
    ).toEqual({
      source: 'https://app.incident.io/shippo/incidents/230',
      title: 'Webhooks delayed',
      kind: 'incident',
      severity: 'SEV1',
    })
    expect(await screen.findByRole('heading', { name: 'Webhooks delayed' })).toBeInTheDocument()
  })

  it('the Overview edits title, severity, status and notes, and adds and removes sources', async () => {
    const user = userEvent.setup()
    renderShell([featureModule], '/incidents/i2')
    expect(
      await screen.findByRole('heading', { name: 'Label purchase p95 above 4 s' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /incident\.io 221/ })).toHaveAttribute(
      'href',
      'https://app.incident.io/shippo/incidents/221',
    )
    const patches = () => backend.state.calls.filter((c) => c.method === 'PATCH').map((c) => c.body)

    await user.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'investigating')
    await waitFor(() => expect(patches()).toEqual([{ status: 'investigating' }]))
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Severity' }), 'SEV1')
    await waitFor(() => expect(patches()).toHaveLength(2))
    await user.type(screen.getByRole('textbox', { name: 'Notes' }), 'Rolled back #402')
    await waitFor(() => expect(patches().at(-1)).toEqual({ notes_md: 'Rolled back #402' }), {
      timeout: 2000,
    })

    const sources = screen.getByRole('region', { name: 'Sources' })
    await user.type(within(sources).getByRole('textbox', { name: 'Add a link' }), 'nonsense')
    await user.click(within(sources).getByRole('button', { name: 'Add' }))
    expect(await within(sources).findByRole('alert')).toHaveTextContent('Not a Jira key')
    await user.clear(within(sources).getByRole('textbox', { name: 'Add a link' }))
    await user.type(within(sources).getByRole('textbox', { name: 'Add a link' }), 'CET-1840')
    await user.click(within(sources).getByRole('button', { name: 'Add' }))
    expect(await within(sources).findByText('CET-1840')).toBeInTheDocument()
    await user.click(within(sources).getByRole('button', { name: 'Remove incident.io 221' }))
    await waitFor(() => expect(within(sources).queryByText('incident.io 221')).toBeNull())

    await user.click(screen.getByRole('tab', { name: 'Signals' }))
    expect(
      screen.getByText('Signals appear here once the app reads the sources.'),
    ).toBeInTheDocument()
  })

  it('an empty list explains how to start', async () => {
    backend.state.items = []
    renderShell([featureModule], '/incidents')
    expect(await screen.findByText('No investigations yet')).toBeInTheDocument()
  })
})
