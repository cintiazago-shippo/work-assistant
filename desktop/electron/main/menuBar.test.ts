import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  menuBarText,
  POLL_MS,
  REFRESH_DEBOUNCE_MS,
  summaryFetcher,
  type TodoSummary,
  TodosLeftCounter,
  todosLeft,
} from './menuBar'

const summary = (open_today: number, overdue = 0): TodoSummary => ({
  open_today,
  overdue,
  done_today: 0,
})

describe('menu bar text', () => {
  it('counts today and overdue as left', () => {
    expect(todosLeft(summary(2, 3))).toBe(5)
  })

  it.each([
    [null, '', 'Work Assistant'],
    [0, '', 'Work Assistant: nothing left today'],
    [1, '1', 'Work Assistant: 1 todo left today'],
    [4, '4', 'Work Assistant: 4 todos left today'],
  ])('%s → %j', (left, title, tooltip) => {
    expect(menuBarText(left)).toEqual({ title, tooltip })
  })
})

describe('TodosLeftCounter', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('counts on connect, debounces refreshes and polls', async () => {
    const changes: (number | null)[] = []
    let current = summary(3)
    const fetchSummary = vi.fn(async () => current)
    const counter = new TodosLeftCounter((left) => changes.push(left))

    counter.connect(fetchSummary)
    await vi.waitFor(() => expect(changes).toEqual([3]))

    current = summary(2)
    counter.refresh()
    counter.refresh()
    counter.refresh()
    await vi.advanceTimersByTimeAsync(REFRESH_DEBOUNCE_MS)
    expect(fetchSummary).toHaveBeenCalledTimes(2) // one for the burst
    expect(changes).toEqual([3, 2])

    current = summary(0, 1)
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(changes).toEqual([3, 2, 1])
    counter.stop()
  })

  it('keeps the last count when the backend fails, and clears it on disconnect', async () => {
    const changes: (number | null)[] = []
    const fetchSummary = vi
      .fn<() => Promise<TodoSummary>>()
      .mockResolvedValueOnce(summary(2))
      .mockRejectedValue(new Error('down'))
    const counter = new TodosLeftCounter((left) => changes.push(left))

    counter.connect(fetchSummary)
    await vi.waitFor(() => expect(changes).toEqual([2]))
    await counter.refreshNow()
    expect(counter.value).toBe(2)

    counter.connect(null)
    expect(changes).toEqual([2, null])
  })
})

describe('summaryFetcher', () => {
  it('sends the session token', async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify(summary(1)), { status: 200 }))
    const fetchSummary = summaryFetcher(
      { apiBaseUrl: 'http://127.0.0.1:9/api/v1', token: 'secret' },
      fetchImpl,
    )

    expect(await fetchSummary()).toEqual(summary(1))
    expect(fetchImpl).toHaveBeenCalledWith('http://127.0.0.1:9/api/v1/todos/summary', {
      headers: { Authorization: 'Bearer secret' },
    })
  })

  it('fails on HTTP errors', async () => {
    const fetchSummary = summaryFetcher(
      { apiBaseUrl: 'http://x/api/v1', token: 't' },
      async () => new Response('', { status: 503 }),
    )
    await expect(fetchSummary()).rejects.toThrow('HTTP 503')
  })
})
