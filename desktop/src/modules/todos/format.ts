/** Dates as the todos list shows them. Dates are `YYYY-MM-DD` in the user's timezone. */

const DAY_MS = 24 * 60 * 60 * 1000

export function localToday(now: Date = new Date()): string {
  return now.toLocaleDateString('sv') // ISO date in local time
}

function parse(day: string): Date {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1)
}

export function addDays(day: string, days: number): string {
  const date = parse(day)
  date.setDate(date.getDate() + days)
  return localToday(date)
}

/** Whole days from `today` to `day` (negative = in the past). */
export function daysFrom(today: string, day: string): number {
  return Math.round((parse(day).getTime() - parse(today).getTime()) / DAY_MS)
}

/** "Today", "Tomorrow", "Fri" (this week), "Dec 24"; overdue: "Yesterday", "3 days ago". */
export function formatDue(day: string, today: string = localToday()): string {
  const days = daysFrom(today, day)
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  if (days === -1) return 'Yesterday'
  if (days < -1) return `${-days} days ago`
  const date = parse(day)
  if (days < 7) return date.toLocaleDateString('en-US', { weekday: 'short' })
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

export const MAX_TAGS = 10
export const MAX_NOTES = 10_000

/** The edit row's tags field: separated by spaces or commas, `#` optional, lowercase,
 * no repeats (same tags as quick add: `reviews #q4` → `reviews`, `q4`). */
export function parseTags(text: string): string[] {
  const tags = text
    .split(/[\s,]+/)
    .map((tag) => tag.replace(/^#+/, '').toLowerCase())
    .filter(Boolean)
  return [...new Set(tags)]
}

export function sameTags(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((tag, i) => tag === b[i])
}
