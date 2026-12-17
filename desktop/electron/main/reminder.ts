/**
 * The reminder to close the day (F6 PRF-FR-10, M4-D5, D14-D16, S4.5).
 *
 * The main process owns the timer because it outlives the window (on macOS the app keeps
 * running in the menu bar). The backend says when the reminder is due (`next_at`); this
 * reads it again when the timer fires, reports it shown (once per work day, also across a
 * relaunch) and only then shows the notification.
 */

/** What `GET /performance/reminder` returns (the fields used here). */
export interface ReminderState {
  enabled: boolean
  /** The work day it is now (YYYY-MM-DD). */
  day: string
  next_at: string | null
  /** Set while the reminder is due (the backend's clock decides). */
  message: string | null
}

export interface ReminderBackend {
  get(): Promise<ReminderState>
  /** Resolves `false` when it already showed for that day (409). */
  markShown(day: string): Promise<boolean>
}

export type Notify = (title: string, body: string, onClick: () => void) => void

export const REMINDER_TITLE = 'Time to close the day'
/** Looked at again at least this often (the day rolling over, a change in another window). */
export const REMINDER_POLL_MS = 15 * 60_000
export const REMINDER_DEBOUNCE_MS = 500

export class CloseDayReminder {
  private backend: ReminderBackend | null = null
  private timer: ReturnType<typeof setTimeout> | null = null
  private pending: ReturnType<typeof setTimeout> | null = null
  private checking: Promise<void> | null = null

  constructor(
    private readonly notify: Notify,
    private readonly openReview: () => void,
    private readonly now: () => number = Date.now,
  ) {}

  /** Start against a ready backend (`null` when it stops). */
  connect(backend: ReminderBackend | null): void {
    this.backend = backend
    this.clear()
    if (backend) void this.check()
  }

  /** Look again soon: the day was closed, the setting changed, the Mac woke up. */
  refresh(): void {
    if (this.pending !== null) clearTimeout(this.pending)
    this.pending = setTimeout(() => {
      this.pending = null
      void this.check()
    }, REMINDER_DEBOUNCE_MS)
  }

  /** Read the reminder; show it if due, else wait for `next_at` (or the next poll). */
  check(): Promise<void> {
    this.checking ??= this.run().finally(() => {
      this.checking = null
    })
    return this.checking
  }

  stop(): void {
    this.connect(null)
    if (this.pending !== null) clearTimeout(this.pending)
    this.pending = null
  }

  private async run(): Promise<void> {
    const backend = this.backend
    if (!backend) return
    let state: ReminderState
    try {
      state = await backend.get()
    } catch {
      this.schedule(REMINDER_POLL_MS) // backend restarting: try again later
      return
    }
    if (backend !== this.backend) return
    // Due is the backend's call (its clock decides; `message` is set only while due).
    if (state.message !== null) {
      if (await this.claim(backend, state.day)) {
        this.notify(REMINDER_TITLE, state.message, this.openReview)
        return this.run() // the next one (tomorrow, or later this week)
      }
      this.schedule(REMINDER_POLL_MS) // shown by another run, or couldn't record it
      return
    }
    const wait = state.next_at === null ? REMINDER_POLL_MS : Date.parse(state.next_at) - this.now()
    this.schedule(Math.min(Math.max(wait, 1_000), REMINDER_POLL_MS))
  }

  private async claim(backend: ReminderBackend, day: string): Promise<boolean> {
    try {
      return await backend.markShown(day)
    } catch {
      return false // couldn't record it: better no notification than one every poll
    }
  }

  private schedule(ms: number): void {
    this.clear()
    this.timer = setTimeout(() => {
      this.timer = null
      void this.check()
    }, ms)
  }

  private clear(): void {
    if (this.timer !== null) clearTimeout(this.timer)
    this.timer = null
  }
}

/** Talks to the backend with the session token. */
export function reminderBackend(
  backend: { apiBaseUrl: string; token: string },
  fetchImpl: (url: string, init: RequestInit) => Promise<Response>,
): ReminderBackend {
  const url = `${backend.apiBaseUrl}/performance/reminder`
  const headers = { Authorization: `Bearer ${backend.token}` }
  return {
    async get() {
      const response = await fetchImpl(url, { headers })
      if (!response.ok) throw new Error(`reminder: HTTP ${response.status}`)
      return (await response.json()) as ReminderState
    },
    async markShown(day) {
      const response = await fetchImpl(`${url}:shown`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ day }),
      })
      if (response.status === 409) return false
      if (!response.ok) throw new Error(`reminder shown: HTTP ${response.status}`)
      return true
    },
  }
}
