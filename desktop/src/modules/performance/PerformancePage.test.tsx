import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const day = { kind: 'day', start: '2026-12-08', end: '2026-12-08' }
let goals: unknown[] = []

beforeEach(() => {
  goals = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    if (new URL(request.url).pathname === '/api/v1/performance/goals') {
      return json({ day, week: day, month: day, goals })
    }
    return json({ status: 'ok', version: '0.1.0', database: 'ok' })
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

describe('Performance page', () => {
  it('shows the empty state', async () => {
    renderShell([featureModule], '/performance')
    expect(await screen.findByText('No goals yet')).toBeInTheDocument()
  })

  it('lists goals with their progress', async () => {
    goals = [
      {
        id: '1',
        title: 'Close 3 todos',
        period: day,
        kind: 'todos_closed',
        target: 3,
        progress: 2,
        achieved: false,
        parent_id: null,
        status: 'active',
        created_at: '2026-12-08T15:00:00Z',
        version: 2,
      },
    ]
    renderShell([featureModule], '/performance')
    expect(await screen.findByText('Close 3 todos')).toBeInTheDocument()
    expect(screen.getByText('day · 2/3')).toBeInTheDocument()
  })
})
