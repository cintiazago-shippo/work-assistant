import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { WorkAssistantBridge } from '@/shared/bridge'
import { fakeBackend, renderShell } from '@/test/render'

import { modules } from './modules'

const health = (body: object) => () =>
  new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal(
    'fetch',
    fakeBackend({ '/health': health({ status: 'ok', version: '0.1.0', database: 'ok' }) }),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

describe('Shell', () => {
  it('opens a page the main process asks for, only from the allowed list (S4.5)', async () => {
    let open: ((route: string) => void) | undefined
    window.workAssistant = {
      onOpenRoute: (listener: (route: string) => void) => {
        open = listener
        return () => {}
      },
    } as unknown as WorkAssistantBridge
    const { router } = renderShell(modules)
    await waitFor(() => expect(open).toBeDefined())
    act(() => open?.('/agents'))
    expect(router.state.location.pathname).toBe('/dashboard')
    act(() => open?.('/performance/review'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/performance/review'))
    window.workAssistant = undefined
  })

  it('lists every section in spec order with settings at the bottom', () => {
    renderShell(modules)

    const labels = within(screen.getByRole('complementary', { name: 'Sections' }))
      .getAllByRole('link')
      .map((link) => link.textContent?.replace(/(⌘|Ctrl\+).*/, '').trim())
    const planned = ['Dashboard', 'Todos', 'Tasks', 'Incidents', 'Reviews', 'Study', 'Performance']
    expect(labels.filter((l) => planned.includes(l ?? ''))).toEqual(planned)
    expect(labels[labels.indexOf('Performance') + 1]).toBe('Impact') // M3.5-D3
    expect(labels.at(-1)).toBe('Settings')
  })

  it('shows the current section in the header', () => {
    renderShell(modules, '/reviews')

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Reviews')
  })

  it('jumps to a section with Ctrl/⌘ + digit', async () => {
    const { router } = renderShell(modules)

    await userEvent.keyboard('{Control>}3{/Control}')

    await waitFor(() => expect(router.state.location.pathname).toBe('/tasks'))
  })

  it('opens settings with Ctrl/⌘ + comma', async () => {
    const { router } = renderShell(modules)

    await userEvent.keyboard('{Control>},{/Control}')

    await waitFor(() => expect(router.state.location.pathname).toBe('/settings'))
  })

  it('ignores digits without the modifier', async () => {
    const { router } = renderShell(modules)

    await userEvent.keyboard('3')

    expect(router.state.location.pathname).toBe('/dashboard')
  })

  it('toggles the details panel', async () => {
    renderShell(modules)
    expect(screen.queryByRole('complementary', { name: 'Details panel' })).toBeNull()

    await userEvent.click(screen.getByRole('button', { name: 'Open details panel' }))

    expect(screen.getByRole('complementary', { name: 'Details panel' })).toBeInTheDocument()
  })

  it('shows backend and database health in the status bar', async () => {
    renderShell(modules)

    expect(await screen.findByText('Backend: 0.1.0')).toBeInTheDocument()
    expect(screen.getByText('Database: ok')).toBeInTheDocument()
  })

  it('shows an unavailable database', async () => {
    vi.stubGlobal(
      'fetch',
      fakeBackend({
        '/health': health({ status: 'degraded', version: '0.1.0', database: 'unavailable' }),
      }),
    )
    renderShell(modules)

    expect(await screen.findByText('Database: unavailable')).toBeInTheDocument()
  })

  it('shows an unreachable backend', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new TypeError('Failed to fetch')
    })
    renderShell(modules)

    expect(await screen.findByText('Backend: unreachable')).toBeInTheDocument()
  })
})
