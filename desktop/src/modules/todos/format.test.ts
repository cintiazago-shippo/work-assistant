import { describe, expect, it } from 'vitest'

import { addDays, daysFrom, formatDue, parseTags } from './format'

const TUESDAY = '2026-12-08'

describe('formatDue', () => {
  it.each([
    [TUESDAY, 'Today'],
    ['2026-12-09', 'Tomorrow'],
    ['2026-12-11', 'Fri'],
    ['2026-12-24', 'Dec 24'],
    ['2026-12-07', 'Yesterday'],
    ['2026-12-05', '3 days ago'],
  ])('%s → %s', (day, label) => {
    expect(formatDue(day, TUESDAY)).toBe(label)
  })

  it('counts days across month ends and DST changes', () => {
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(daysFrom('2026-10-31', '2026-11-03')).toBe(3)
  })
})

describe('parseTags (TOD-FR-03 edit row)', () => {
  it('splits on spaces and commas, drops #, lowercases and dedupes', () => {
    expect(parseTags('#Reviews, q4  q4,,#')).toEqual(['reviews', 'q4'])
    expect(parseTags('   ')).toEqual([])
  })
})
