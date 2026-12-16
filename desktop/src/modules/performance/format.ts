/** Period labels and date steps. Dates are `YYYY-MM-DD` in the user's timezone. */

import type { Goal } from './api'

type Period = Goal['period']

function parse(day: string): Date {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1)
}

export function localToday(now: Date = new Date()): string {
  return now.toLocaleDateString('sv')
}

export function shiftDay(day: string, days: number): string {
  const date = parse(day)
  date.setDate(date.getDate() + days)
  return localToday(date)
}

const short = (day: string) =>
  parse(day).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })

/** "Today · Tue, Dec 8", "Dec 7 – 13", "Nov 30 – Dec 6", "December 2026". */
export function periodLabel(period: Period, today: string = localToday()): string {
  if (period.kind === 'day') {
    const label = parse(period.start).toLocaleDateString('en-US', {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    })
    return period.start === today ? `Today · ${label}` : label
  }
  if (period.kind === 'week') {
    const sameMonth = period.start.slice(0, 7) === period.end.slice(0, 7)
    const end = sameMonth ? String(parse(period.end).getDate()) : short(period.end)
    return `${short(period.start)} – ${end}`
  }
  return parse(period.start).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
}

export const PERIOD_TITLE: Record<Period['kind'], string> = {
  day: 'Day',
  week: 'Week',
  month: 'Month',
}

/** Longer periods a goal of `kind` can roll up into (PRF-FR-03). */
export const PARENT_PERIODS: Record<Period['kind'], Period['kind'][]> = {
  day: ['week', 'month'],
  week: ['month'],
  month: [],
}

/** "Wednesday, December 16". */
export function dayTitle(day: string): string {
  return parse(day).toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })
}

/** "Wed, Dec 16". */
export function dayShort(day: string): string {
  return parse(day).toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  })
}

/** "18:42" in the user's locale. */
export function clockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

/** The Monday after `day` (never `day` itself). */
export function nextMonday(day: string): string {
  const weekday = parse(day).getDay() // 0 = Sunday
  return shiftDay(day, (8 - weekday) % 7 || 7)
}

/** "2026-12" → "December 2026". */
export function monthTitle(month: string): string {
  return parse(`${month}-01`).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
}

export function shiftMonth(month: string, months: number): string {
  const date = parse(`${month}-01`)
  date.setMonth(date.getMonth() + months)
  return localToday(date).slice(0, 7)
}
