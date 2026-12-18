import { act, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { StartupStatus, WorkAssistantBridge } from '@/shared/bridge'

import { StartupGate } from './StartupGate'

function fakeBridge(initial: StartupStatus) {
  let listener: (s: StartupStatus) => void = () => {}
  const api: WorkAssistantBridge = {
    getStartupStatus: async () => initial,
    onStartupStatus: (l) => {
      listener = l
      return () => {}
    },
    retryStartup: async () => {},
    openExternal: async () => {},
    reportChange: () => {},
    closeWindow: () => {},
    showQuickAdd: () => {},
    chooseFolder: async () => null,
    onWindowShown: () => () => {},
    onOpenRoute: () => () => {},
    setPresenting: () => Promise.resolve(),
    onLeftFullScreen: () => () => {},
    saveDeck: vi.fn(async () => null),
    openSavedFile: vi.fn(async () => {}),
    showSavedFile: vi.fn(async () => {}),
    platform: 'darwin',
  }
  window.workAssistant = api
  return { push: (s: StartupStatus) => act(() => listener(s)) }
}

afterEach(() => {
  delete window.workAssistant
  useConnection.setState({ backend: null })
})

describe('StartupGate', () => {
  it('shows startup until ready, then the app with the backend connection set', async () => {
    const backend = { apiBaseUrl: 'http://127.0.0.1:9/api/v1', token: 'tok' }
    const { push } = fakeBridge({ state: 'starting', step: 'checking-docker' })

    render(
      <StartupGate>
        <p>the app</p>
      </StartupGate>,
    )
    expect(await screen.findByText('Checking Docker')).toBeInTheDocument()
    expect(screen.queryByText('the app')).toBeNull()

    push({ state: 'ready', backend })

    expect(await screen.findByText('the app')).toBeInTheDocument()
    expect(useConnection.getState().backend).toEqual(backend)
  })

  it('small windows show one line while the app starts', async () => {
    fakeBridge({ state: 'starting', step: 'starting-backend' })
    render(
      <StartupGate compact>
        <p>ready</p>
      </StartupGate>,
    )

    expect(await screen.findByText('Work Assistant is starting…')).toBeInTheDocument()
  })
})
