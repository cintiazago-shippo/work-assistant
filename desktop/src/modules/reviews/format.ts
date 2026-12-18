import type { ReviewItem } from './api'

/** "26 h" under two days, then "3 d" (weekday hours, as the score counts them). */
export function waiting(hours: number): string {
  return hours < 48 ? `${Math.round(hours)} h` : `${Math.round(hours / 24)} d`
}

export function size(item: ReviewItem): string {
  return `+${item.additions} / \u2212${item.deletions}`
}

/** "You", or the team(s) it was requested through. */
export function requestedFrom(item: ReviewItem): string {
  if (item.to_me) return 'You'
  return item.teams.length ? item.teams.map((t) => `@${t}`).join(', ') : 'Your team'
}

export function isUrgent(item: ReviewItem): boolean {
  return item.labels.some((l) => l.toLowerCase() === 'urgent')
}

export const CI: Record<string, { label: string; className: string }> = {
  passing: {
    label: 'Passing',
    className: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  },
  failing: {
    label: 'Failing',
    className: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  },
  running: {
    label: 'Running',
    className: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
  },
  none: { label: 'No CI', className: 'text-zinc-500' },
}

/** "just now", "3 min ago", "2 h ago". */
export function ago(iso: string, now: Date = new Date()): string {
  const minutes = Math.max(0, Math.round((now.getTime() - new Date(iso).getTime()) / 60_000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  return `${Math.round(minutes / 60)} h ago`
}

export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

/** When a snooze ends, for the snoozed list. */
export function wakes(item: ReviewItem): string {
  if (!item.snooze) return ''
  if (item.snooze.until_new_commits) return 'until new commits'
  const until = new Date(item.snooze.until ?? '')
  const today = new Date()
  const sameDay = until.toDateString() === today.toDateString()
  const day = sameDay ? 'today' : until.toLocaleDateString([], { weekday: 'short' })
  return `until ${day} ${clock(until.toISOString())}`
}
