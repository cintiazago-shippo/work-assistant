import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { WorkAssistantBridge } from '@/shared/bridge'

import { QuickAddWindow } from './QuickAddWindow'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

let shown: () => void = () => {}
const closeWindow = vi.fn()
const added: string[] = []

beforeEach(() => {
  added.length = 0
  closeWindow.mockClear()
  window.workAssistant = {
    platform: 'darwin',
    closeWindow,
    onWindowShown: (listener: () => void) => {
      shown = listener
      return () => {}
    },
  } as unknown as WorkAssistantBridge
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const { text } = (await request.json()) as { text: string }
    if (request.url.endsWith(':parse')) {
      return json({ title: text, priority: 'medium', tags: [], due_date: '2026-12-08', links: [] })
    }
    added.push(text)
    return json({ id: '1', title: text, status: 'open', due_date: '2026-12-08' }, 201)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  delete window.workAssistant
  useConnection.setState({ backend: null })
})

function renderWindow() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <QuickAddWindow />
    </QueryClientProvider>,
  )
}

describe('Quick-add window (TOD-FR-04)', () => {
  it('adds on Enter and closes', async () => {
    renderWindow()
    const input = screen.getByRole('textbox', { name: 'New todo' })
    expect(input).toHaveFocus()

    await userEvent.type(input, 'Call the bank{Enter}')

    await waitFor(() => expect(closeWindow).toHaveBeenCalledOnce())
    expect(added).toEqual(['Call the bank'])
  })

  it('Esc clears the text first, then closes', async () => {
    renderWindow()
    const input = screen.getByRole('textbox', { name: 'New todo' })
    await userEvent.type(input, 'half typed')

    await userEvent.keyboard('{Escape}')
    expect(input).toHaveValue('')
    expect(closeWindow).not.toHaveBeenCalled()

    await userEvent.keyboard('{Escape}')
    expect(closeWindow).toHaveBeenCalledOnce()
  })

  it('starts empty each time it is shown again', async () => {
    renderWindow()
    const input = screen.getByRole('textbox', { name: 'New todo' })
    await userEvent.type(input, 'left over')

    act(() => shown())

    expect(input).toHaveValue('')
  })
})
