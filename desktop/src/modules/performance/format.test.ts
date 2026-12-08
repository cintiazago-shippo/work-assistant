import { describe, expect, it } from 'vitest'

import { periodLabel, shiftDay } from './format'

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
