import { describe, expect, it } from 'vitest'

import { databaseUrl, extendedPath } from './config'

describe('config', () => {
  it('adds Docker and Homebrew locations to a minimal PATH once', () => {
    const path = extendedPath('/usr/bin:/bin:/opt/homebrew/bin')
    const parts = path.split(':')

    expect(parts.slice(0, 3)).toEqual(['/usr/bin', '/bin', '/opt/homebrew/bin'])
    expect(parts).toContain('/usr/local/bin')
    expect(parts).toContain('/Applications/Docker.app/Contents/Resources/bin')
    expect(parts.filter((p) => p === '/opt/homebrew/bin')).toHaveLength(1)
  })

  it('escapes the password in the database URL', () => {
    expect(databaseUrl('a/b@c')).toBe(
      'postgresql+psycopg://work_assistant:a%2Fb%40c@127.0.0.1:54329/work_assistant',
    )
  })
})
