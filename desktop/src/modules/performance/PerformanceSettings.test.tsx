import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'

import { PerformanceSettings } from './PerformanceSettings'
import { describeNext, describeReminder, type ReminderView } from './reminder'

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })

const base: ReminderView = {
  enabled: true,
  at: '18:00:00',
  weekdays: [0, 1, 2, 3, 4],
  answered: true,
  day: '2026-12-17',
  today_closed: false,
  next_at: null,
  message: null,
}

let puts: unknown[] = []

beforeEach(() => {
  puts = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    if (request.method === 'PUT') {
      const body = (await request.json()) as Partial<ReminderView>
      puts.push(body)
      return json({ ...base, ...body })
    }
    return json(base)
  })
})

describe('Settings → Performance (S4.5)', () => {
  it('saves the reminder as I change it', async () => {
    const user = userEvent.setup()
    render(
      <QueryClientProvider client={new QueryClient()}>
        <PerformanceSettings />
      </QueryClientProvider>,
    )
    await user.click(await screen.findByRole('button', { name: 'Saturday' }))
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toMatchObject({ enabled: true, weekdays: [0, 1, 2, 3, 4, 5] })

    await user.click(screen.getByRole('checkbox', { name: 'No reminder' }))
    await waitFor(() => expect(puts).toHaveLength(2))
    expect(puts[1]).toMatchObject({ enabled: false })
    expect(await screen.findByText(/^No reminder\./)).toBeInTheDocument()
  })
})

describe('reminder wording', () => {
  it('reads naturally', () => {
    expect(describeReminder('18:00:00', [0, 1, 2, 3, 4])).toBe('18:00 on weekdays')
    expect(describeReminder('17:30', [2, 0])).toBe('17:30 on Mon, Wed')
    const now = new Date(2026, 11, 17, 9, 0)
    const at = (h: number, d = 17) => new Date(2026, 11, d, h, 0).toISOString()
    expect(describeNext({ ...base, next_at: at(18) }, now)).toBe('Next: today at 18:00')
    expect(describeNext({ ...base, next_at: at(18, 18) }, now)).toBe('Next: tomorrow at 18:00')
    expect(describeNext({ ...base, next_at: at(8) }, now)).toBe('Due now')
    expect(describeNext({ ...base, enabled: false }, now)).toBe('No reminder')
  })
})
