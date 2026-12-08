/**
 * Menu bar (tray) counter: todos left today (specs/08 "Tray icon with counters", TOD-FR-04).
 * No Electron imports, so the logic is unit-tested; index.ts wires it to the Tray.
 */

export interface TodoSummary {
  open_today: number
  overdue: number
  done_today: number
}

/** What is left to do today: today's open todos plus overdue ones. */
export function todosLeft(summary: TodoSummary): number {
  return summary.open_today + summary.overdue
}

/** Title next to the icon (macOS) and tooltip. `null` = unknown (backend not ready). */
export function menuBarText(left: number | null): { title: string; tooltip: string } {
  if (left === null) return { title: '', tooltip: 'Work Assistant' }
  if (left === 0) return { title: '', tooltip: 'Work Assistant: nothing left today' }
  return {
    title: String(left),
    tooltip: `Work Assistant: ${left} ${left === 1 ? 'todo' : 'todos'} left today`,
  }
}

interface Timers {
  setTimeout: (fn: () => void, ms: number) => unknown
  clearTimeout: (handle: unknown) => void
  setInterval: (fn: () => void, ms: number) => unknown
  clearInterval: (handle: unknown) => void
}

export const REFRESH_DEBOUNCE_MS = 300
export const POLL_MS = 60_000

/**
 * Keeps the count fresh: on demand (a todos event arrived, the quick-add window closed),
 * debounced, plus a slow poll for the day rolling over. Failures keep the last count.
 */
export class TodosLeftCounter {
  private left: number | null = null
  private pending: unknown = null
  private poll: unknown = null
  private fetchSummary: (() => Promise<TodoSummary>) | null = null

  constructor(
    private readonly onChange: (left: number | null) => void,
    private readonly timers: Timers = globalThis as unknown as Timers,
  ) {}

  get value(): number | null {
    return this.left
  }

  /** Start counting against a ready backend (`null` when it stops). */
  connect(fetchSummary: (() => Promise<TodoSummary>) | null): void {
    this.fetchSummary = fetchSummary
    if (this.poll !== null) this.timers.clearInterval(this.poll)
    this.poll = null
    if (fetchSummary === null) {
      this.set(null)
      return
    }
    this.poll = this.timers.setInterval(() => void this.refreshNow(), POLL_MS)
    void this.refreshNow()
  }

  /** Refresh soon; bursts of calls make one request. */
  refresh(): void {
    if (this.pending !== null) this.timers.clearTimeout(this.pending)
    this.pending = this.timers.setTimeout(() => {
      this.pending = null
      void this.refreshNow()
    }, REFRESH_DEBOUNCE_MS)
  }

  async refreshNow(): Promise<void> {
    const fetchSummary = this.fetchSummary
    if (!fetchSummary) return
    try {
      this.set(todosLeft(await fetchSummary()))
    } catch {
      // Backend restarting or busy: keep showing the last count.
    }
  }

  stop(): void {
    this.connect(null)
    if (this.pending !== null) this.timers.clearTimeout(this.pending)
  }

  private set(left: number | null): void {
    if (left === this.left) return
    this.left = left
    this.onChange(left)
  }
}

/** Fetches the summary from the backend with the session token. */
export function summaryFetcher(
  backend: { apiBaseUrl: string; token: string },
  fetchImpl: (url: string, init: RequestInit) => Promise<Response>,
): () => Promise<TodoSummary> {
  return async () => {
    const response = await fetchImpl(`${backend.apiBaseUrl}/todos/summary`, {
      headers: { Authorization: `Bearer ${backend.token}` },
    })
    if (!response.ok) throw new Error(`summary: HTTP ${response.status}`)
    return (await response.json()) as TodoSummary
  }
}
