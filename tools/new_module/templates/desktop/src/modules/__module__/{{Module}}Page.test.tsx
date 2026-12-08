import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

let items: { id: string; title: string; created_at: string; version: number }[] = []

beforeEach(() => {
  items = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    if (url.pathname === '/api/v1/{{module}}' && request.method === 'GET') return json(items)
    if (url.pathname === '/api/v1/{{module}}' && request.method === 'POST') {
      const { title } = (await request.json()) as { title: string }
      const item = { id: String(items.length + 1), title, created_at: '2026-12-08T15:00:00Z', version: 1 }
      items = [item, ...items]
      return json(item, 201)
    }
    return json({ status: 'ok', version: '0.1.0', database: 'ok' })
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

describe('{{label}} page', () => {
  it('shows the empty state, then lists what was added', async () => {
    renderShell([featureModule], '/{{module}}')
    expect(await screen.findByText('No {{label_lower}} yet')).toBeInTheDocument()

    await userEvent.type(screen.getByRole('textbox', { name: 'New {{entity_label}}' }), 'First')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))

    expect(await screen.findByText('First')).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'New {{entity_label}}' })).toHaveValue(''),
    )
  })
})
