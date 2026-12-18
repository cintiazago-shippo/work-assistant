import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'

import { ImpactSettings } from './ImpactSettings'

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })

let stored: string | null
let puts: unknown[] = []

beforeEach(() => {
  stored = null
  puts = []
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    if (request.method === 'PUT') {
      const body = (await request.json()) as { name: string }
      puts.push(body)
      stored = body.name.trim() || null
    }
    const suggestion = 'Cintia Oliveira Zago'
    return json({ name: stored, suggestion, shown: stored ?? suggestion })
  })
})

const renderIt = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ImpactSettings />
    </QueryClientProvider>,
  )

describe('Settings → Impact (S3.5.5)', () => {
  it('suggests my Jira name and saves the name I type', async () => {
    const user = userEvent.setup()
    renderIt()
    const input = await screen.findByRole('textbox', { name: 'Name on the slides' })
    await waitFor(() =>
      expect(input).toHaveAttribute('placeholder', 'Cintia Oliveira Zago (suggested)'),
    )
    await user.type(input, 'Cintia Zago')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(puts).toEqual([{ name: 'Cintia Zago' }]))
    expect(await screen.findByRole('textbox', { name: 'Name on the slides' })).toHaveValue(
      'Cintia Zago',
    )
  })

  it('uses the suggestion in one click', async () => {
    const user = userEvent.setup()
    renderIt()
    await user.click(await screen.findByRole('button', { name: 'Use “Cintia Oliveira Zago”' }))
    await waitFor(() => expect(puts).toEqual([{ name: 'Cintia Oliveira Zago' }]))
  })
})
