import { describe, expect, it } from 'vitest'

import { joinArgs, splitArgs } from './args'

describe('splitArgs', () => {
  it('splits on spaces and keeps quoted parts together', () => {
    expect(splitArgs('-y  @acme/mcp --header "X-Team: core" \'a b\'')).toEqual([
      '-y',
      '@acme/mcp',
      '--header',
      'X-Team: core',
      'a b',
    ])
  })

  it('keeps empty quoted arguments and escapes', () => {
    expect(splitArgs('"" a\\ b')).toEqual(['', 'a b'])
    expect(splitArgs('   ')).toEqual([])
  })

  it('round-trips with joinArgs', () => {
    const args = ['-y', 'x y', 'say "hi"', '', 'C:\\path']
    expect(splitArgs(joinArgs(args))).toEqual(args)
  })
})
