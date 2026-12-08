import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { connectLiveUpdates, onDomainEvent, useLiveState } from './live'
import type { EventEnvelope } from './types'

/** Minimal EventSource fake the tests drive by hand. */
class FakeEventSource {
  static last: FakeEventSource | null = null
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  onmessage: ((e: MessageEvent<string>) => void) | null = null
  closed = false
  private named = new Map<string, () => void>()

  constructor(readonly url: string) {
    FakeEventSource.last = this
  }
  addEventListener(type: string, handler: () => void): void {
    this.named.set(type, handler)
  }
  close(): void {
    this.closed = true
  }
  open(): void {
    this.onopen?.()
  }
  fail(): void {
    this.onerror?.()
  }
  message(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }))
  }
  emit(type: string): void {
    this.named.get(type)?.()
  }
}

function current(): FakeEventSource {
  if (!FakeEventSource.last) throw new Error('no EventSource was created')
  return FakeEventSource.last
}

const backend = { apiBaseUrl: 'http://127.0.0.1:4242/api/v1', token: 'a b&c' }
const envelope: EventEnvelope = {
  id: '7',
  type: 'Todos.TodoCompleted',
  occurred_at: '2026-12-08T15:00:00Z',
  module: 'todos',
  aggregate_id: 't1',
  data: { title: 'x' },
}

let queryClient: QueryClient

beforeEach(() => {
  vi.stubGlobal('EventSource', FakeEventSource)
  queryClient = new QueryClient()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('live updates', () => {
  it('connects to the stream with the token and reports the connection state', () => {
    connectLiveUpdates(backend, queryClient)
    const source = current()

    expect(source.url).toBe('http://127.0.0.1:4242/api/v1/events/stream?token=a%20b%26c')
    expect(useLiveState.getState().state).toBe('connecting')
    source.open()
    expect(useLiveState.getState().state).toBe('live')
    source.fail()
    expect(useLiveState.getState().state).toBe('reconnecting')
  })

  it("refetches the event's module queries and notifies listeners", () => {
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    const seen: EventEnvelope[] = []
    const off = onDomainEvent((e) => seen.push(e))
    connectLiveUpdates(backend, queryClient)

    current().message(JSON.stringify(envelope))

    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['todos'] })
    expect(seen).toEqual([envelope])
    off()
  })

  it('refetches everything on reset and ignores malformed messages', () => {
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    connectLiveUpdates(backend, queryClient)

    current().message('not json')
    expect(invalidate).not.toHaveBeenCalled()

    current().emit('reset')
    expect(invalidate).toHaveBeenCalledWith()
  })

  it('closes the connection on cleanup', () => {
    const disconnect = connectLiveUpdates(backend, queryClient)

    disconnect()

    expect(current().closed).toBe(true)
  })
})
