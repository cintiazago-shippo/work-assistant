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
