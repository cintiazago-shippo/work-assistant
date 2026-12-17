import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  CloseDayReminder,
  REMINDER_DEBOUNCE_MS,
  REMINDER_POLL_MS,
  REMINDER_TITLE,
  type ReminderBackend,
  type ReminderState,
  reminderBackend,
} from './reminder'

const T0 = Date.parse('2026-12-17T20:00:00Z') // 17:00 in São Paulo

function fakeBackend(states: ReminderState[]) {
  const shown: string[] = []
  const backend: ReminderBackend & { shown: string[]; calls: number } = {
    shown,
    calls: 0,
    get: vi.fn(async () => {
      backend.calls += 1
      return states[Math.min(backend.calls - 1, states.length - 1)] as ReminderState
    }),
    markShown: vi.fn(async (day: string) => {
      if (shown.includes(day)) return false
      shown.push(day)
      return true
    }),
  }
  return backend
}

const at = (offsetMs: number) => new Date(T0 + offsetMs).toISOString()
const off: ReminderState = { enabled: false, day: '2026-12-17', next_at: null, message: null }
const later = (ms: number): ReminderState => ({
  enabled: true,
  day: '2026-12-17',
  next_at: at(ms),
  message: null,
})
const due: ReminderState = {
  enabled: true,
  day: '2026-12-17',
  next_at: at(0),
  message: '6 of 9 planned todos done',
}
const tomorrow = later(24 * 3600_000)

describe('CloseDayReminder (PRF-FR-10, M4-D5)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(T0)
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('waits for next_at, reads again, records it shown, then notifies', async () => {
    const notify = vi.fn()
    const openReview = vi.fn()
    const backend = fakeBackend([later(60_000), due, tomorrow])
    const reminder = new CloseDayReminder(notify, openReview)

    reminder.connect(backend)
    await vi.advanceTimersByTimeAsync(0)
    expect(notify).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(60_000)
    expect(backend.shown).toEqual(['2026-12-17'])
    expect(notify).toHaveBeenCalledWith(REMINDER_TITLE, '6 of 9 planned todos done', openReview)
    expect(backend.calls).toBe(3) // then looked again for the next one
    reminder.stop()
  })

  it('M4-D14: a missed time is shown when the app is back, once', async () => {
    const notify = vi.fn()
    const backend = fakeBackend([due, tomorrow])
    const reminder = new CloseDayReminder(notify, vi.fn())
    reminder.connect(backend)
    await vi.advanceTimersByTimeAsync(0)
    reminder.refresh() // e.g. resume from sleep
    await vi.advanceTimersByTimeAsync(REMINDER_DEBOUNCE_MS)
    expect(notify).toHaveBeenCalledTimes(1)
    reminder.stop()
  })

  it('does not notify when another run already showed it', async () => {
    const notify = vi.fn()
    const backend = fakeBackend([due])
    backend.shown.push('2026-12-17')
    const reminder = new CloseDayReminder(notify, vi.fn())
    reminder.connect(backend)
    await vi.advanceTimersByTimeAsync(0)
    expect(notify).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(REMINDER_POLL_MS - 1)
    expect(backend.calls).toBe(1) // no tight loop
    reminder.stop()
  })

  it('off: polls slowly; a closed day changes next_at so nothing shows', async () => {
    const notify = vi.fn()
    const backend = fakeBackend([off, off])
    const reminder = new CloseDayReminder(notify, vi.fn())
    reminder.connect(backend)
    await vi.advanceTimersByTimeAsync(REMINDER_POLL_MS)
    expect(backend.calls).toBe(2)
    expect(notify).not.toHaveBeenCalled()
    reminder.stop()
  })

  it('keeps trying after a backend error', async () => {
    const backend = fakeBackend([due])
    backend.get = vi.fn().mockRejectedValueOnce(new Error('restarting')).mockResolvedValue(tomorrow)
    const reminder = new CloseDayReminder(vi.fn(), vi.fn())
    reminder.connect(backend)
    await vi.advanceTimersByTimeAsync(REMINDER_POLL_MS)
    expect(backend.get).toHaveBeenCalledTimes(2)
    reminder.stop()
  })
})

describe('reminderBackend', () => {
  it('sends the token and treats 409 as already shown', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(due), { status: 200 }))
      .mockResolvedValueOnce(new Response('{}', { status: 409 }))
    const api = reminderBackend({ apiBaseUrl: 'http://127.0.0.1:9/api/v1', token: 't' }, fetchImpl)
    expect(await api.get()).toEqual(due)
    expect(await api.markShown('2026-12-17')).toBe(false)
    expect(fetchImpl.mock.calls[1]).toEqual([
      'http://127.0.0.1:9/api/v1/performance/reminder:shown',
      expect.objectContaining({ method: 'POST', body: '{"day":"2026-12-17"}' }),
    ])
    expect(fetchImpl.mock.calls[0]?.[1].headers).toEqual({ Authorization: 'Bearer t' })
  })
})
