import { type QueryClient, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { create } from 'zustand'

import { useConnection } from '@/shared/api/connection'
import type { BackendInfo } from '@/shared/bridge'

import type { EventEnvelope, LiveState } from './types'

export const useLiveState = create<{ state: LiveState }>(() => ({ state: 'connecting' }))

type Listener = (event: EventEnvelope) => void
const listeners = new Set<Listener>()

/** Subscribe to every domain event (e.g. for notifications). Returns an unsubscribe function. */
export function onDomainEvent(listener: Listener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/**
 * Keeps the UI live: one EventSource on the backend's event stream. Each event refetches
 * the queries of its module, so **module query keys must start with the module id**
 * (e.g. `['todos', 'list', filters]`). A `reset` (missed events) refetches everything.
 * The browser reconnects by itself and resends `Last-Event-ID`, so nothing is missed.
 */
export function connectLiveUpdates(backend: BackendInfo, queryClient: QueryClient): () => void {
  const url = `${backend.apiBaseUrl}/events/stream?token=${encodeURIComponent(backend.token)}`
  const source = new EventSource(url)
  const setState = (state: LiveState): void => useLiveState.setState({ state })
  setState('connecting')

  source.onopen = () => setState('live')
  source.onerror = () => setState('reconnecting')
  source.onmessage = (message: MessageEvent<string>) => {
    let event: EventEnvelope
    try {
      event = JSON.parse(message.data) as EventEnvelope
    } catch {
      return // not ours: ignore
    }
    void queryClient.invalidateQueries({ queryKey: [event.module] })
    window.workAssistant?.reportChange(event.module) // refreshes the menu bar counters
    for (const listener of listeners) listener(event)
  }
  source.addEventListener('reset', () => {
    void queryClient.invalidateQueries()
  })

  return () => source.close()
}

/** Mount once inside the QueryClientProvider. */
export function useLiveUpdates(): void {
  const backend = useConnection((s) => s.backend)
  const queryClient = useQueryClient()
  useEffect(() => {
    if (!backend) return
    return connectLiveUpdates(backend, queryClient)
  }, [backend, queryClient])
}
