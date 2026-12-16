import { describe, expect, it } from 'vitest'

import {
  dayShort,
  dayTitle,
  monthTitle,
  nextMonday,
  periodLabel,
  shiftDay,
  shiftMonth,
} from './format'

describe('period labels', () => {
  it('labels days, weeks and months', () => {
    const day = { kind: 'day' as const, start: '2026-12-08', end: '2026-12-08' }
    expect(periodLabel(day, '2026-12-08')).toBe('Today · Tue, Dec 8')
    expect(periodLabel(day, '2026-12-09')).toBe('Tue, Dec 8')
    expect(periodLabel({ kind: 'week', start: '2026-12-07', end: '2026-12-13' })).toBe('Dec 7 – 13')
    expect(periodLabel({ kind: 'week', start: '2026-11-30', end: '2026-12-06' })).toBe(
      'Nov 30 – Dec 6',
    )
    expect(periodLabel({ kind: 'month', start: '2026-12-01', end: '2026-12-31' })).toBe(
      'December 2026',
    )
  })

  it('steps across months', () => {
    expect(shiftDay('2026-12-31', 1)).toBe('2027-01-01')
    expect(shiftDay('2026-03-01', -1)).toBe('2026-02-28')
  })
})

describe('day formats (S4.2)', () => {
  it('names days and months', () => {
    expect(dayTitle('2026-12-16')).toBe('Wednesday, December 16')
    expect(dayShort('2026-12-16')).toBe('Wed, Dec 16')
    expect(monthTitle('2026-12')).toBe('December 2026')
  })

  it('steps to the next Monday and month', () => {
    expect(nextMonday('2026-12-16')).toBe('2026-12-21')
    expect(nextMonday('2026-12-21')).toBe('2026-12-28')
    expect(nextMonday('2026-12-20')).toBe('2026-12-21')
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(shiftMonth('2026-01', -1)).toBe('2025-12')
  })
})
