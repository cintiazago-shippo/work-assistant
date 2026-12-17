/** The Impact page's periods (IMP-FR-11), as local calendar days `YYYY-MM-DD`. */

export type PeriodKind = 'last_month' | 'this_month' | 'last_30' | 'this_quarter' | 'custom'

export interface Range {
  from: string
  to: string
}

export interface PeriodRanges {
  current: Range
  /** What it's compared with: the previous calendar month / quarter, or the same days before. */
  previous: Range
}

export const PERIODS: { id: PeriodKind; label: string }[] = [
  { id: 'last_month', label: 'Last month' },
  { id: 'this_month', label: 'This month' },
  { id: 'last_30', label: 'Last 30 days' },
  { id: 'this_quarter', label: 'This quarter' },
  { id: 'custom', label: 'Custom' },
]

const pad = (n: number) => String(n).padStart(2, '0')
export const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const day = (y: number, m: number, d: number) => new Date(y, m, d)
const parse = (s: string) => {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1)
}

/** The same number of days just before `range`. */
export function daysBefore(range: Range): Range {
  const from = parse(range.from)
  const to = parse(range.to)
  const days = Math.round((to.getTime() - from.getTime()) / 86_400_000) + 1
  return {
    from: iso(day(from.getFullYear(), from.getMonth(), from.getDate() - days)),
    to: iso(day(from.getFullYear(), from.getMonth(), from.getDate() - 1)),
  }
}

export function ranges(kind: PeriodKind, now: Date = new Date(), custom?: Range): PeriodRanges {
  const y = now.getFullYear()
  const m = now.getMonth()
  const d = now.getDate()
  const today = iso(now)
  switch (kind) {
    case 'last_month':
      return {
        current: { from: iso(day(y, m - 1, 1)), to: iso(day(y, m, 0)) },
        previous: { from: iso(day(y, m - 2, 1)), to: iso(day(y, m - 1, 0)) },
      }
    case 'this_month': {
      const lastOfPrev = day(y, m, 0).getDate()
      return {
        current: { from: iso(day(y, m, 1)), to: today },
        previous: { from: iso(day(y, m - 1, 1)), to: iso(day(y, m - 1, Math.min(d, lastOfPrev))) },
      }
    }
    case 'last_30': {
      const current = { from: iso(day(y, m, d - 29)), to: today }
      return { current, previous: daysBefore(current) }
    }
    case 'this_quarter': {
      const q = m - (m % 3)
      const elapsed = Math.round((now.getTime() - day(y, q, 1).getTime()) / 86_400_000)
      return {
        current: { from: iso(day(y, q, 1)), to: today },
        previous: {
          from: iso(day(y, q - 3, 1)),
          to: iso(new Date(Math.min(day(y, q - 3, 1 + elapsed).getTime(), day(y, q, 0).getTime()))),
        },
      }
    }
    case 'custom': {
      const current = custom ?? { from: iso(day(y, m - 1, 1)), to: iso(day(y, m, 0)) }
      return { current, previous: daysBefore(current) }
    }
  }
}

/** "Nov 1 – Nov 30, 2026". */
export function rangeLabel(range: Range): string {
  const from = parse(range.from)
  const to = parse(range.to)
  const short = (x: Date) => x.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
  return `${short(from)} – ${short(to)}, ${to.getFullYear()}`
}

/** "2d 4h", "5h", "40m". */
export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return '—'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m`
  const hours = Math.round(seconds / 3600)
  if (hours < 24) return `${hours}h`
  const days = Math.floor(hours / 24)
  const rest = hours % 24
  return rest ? `${days}d ${rest}h` : `${days}d`
}

/** "synced 2 h ago". */
export function ago(isoTime: string, now: Date = new Date()): string {
  const minutes = Math.max(0, Math.round((now.getTime() - Date.parse(isoTime)) / 60_000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.round(hours / 24)
  return `${days} day${days === 1 ? '' : 's'} ago`
}
