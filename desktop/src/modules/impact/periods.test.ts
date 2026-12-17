import { describe, expect, it } from 'vitest'

import { ago, daysBefore, duration, rangeLabel, ranges } from './periods'

const NOW = new Date(2026, 11, 17, 10, 0) // Thu Dec 17, 2026

describe('Impact periods (IMP-FR-11)', () => {
  it('last month compares with the month before', () => {
    expect(ranges('last_month', NOW)).toEqual({
      current: { from: '2026-11-01', to: '2026-11-30' },
      previous: { from: '2026-10-01', to: '2026-10-31' },
    })
  })

  it('this month compares with the same days of last month', () => {
    expect(ranges('this_month', NOW)).toEqual({
      current: { from: '2026-12-01', to: '2026-12-17' },
      previous: { from: '2026-11-01', to: '2026-11-17' },
    })
    expect(ranges('this_month', new Date(2026, 2, 31)).previous).toEqual({
      from: '2026-02-01',
      to: '2026-02-28',
    })
  })

  it('last 30 days, this quarter and custom', () => {
    expect(ranges('last_30', NOW).current).toEqual({ from: '2026-11-18', to: '2026-12-17' })
    expect(ranges('last_30', NOW).previous).toEqual({ from: '2026-10-19', to: '2026-11-17' })
    expect(ranges('this_quarter', NOW).current).toEqual({ from: '2026-10-01', to: '2026-12-17' })
    expect(ranges('this_quarter', NOW).previous.from).toBe('2026-07-01')
    expect(ranges('custom', NOW, { from: '2026-12-01', to: '2026-12-10' }).previous).toEqual({
      from: '2026-11-21',
      to: '2026-11-30',
    })
    expect(daysBefore({ from: '2026-03-01', to: '2026-03-01' })).toEqual({
      from: '2026-02-28',
      to: '2026-02-28',
    })
  })

  it('reads naturally', () => {
    expect(rangeLabel({ from: '2026-11-01', to: '2026-11-30' })).toBe('Nov 1 – Nov 30, 2026')
    expect(duration(null)).toBe('—')
    expect(duration(40 * 60)).toBe('40m')
    expect(duration(5 * 3600)).toBe('5h')
    expect(duration(2 * 86400 + 4 * 3600)).toBe('2d 4h')
    expect(duration(3 * 86400)).toBe('3d')
    expect(ago(new Date(NOW.getTime() - 2 * 3600_000).toISOString(), NOW)).toBe('2 h ago')
  })
})
