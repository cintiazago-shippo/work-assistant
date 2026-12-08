import { existsSync, mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

import { databasePassword, newSessionToken, type SecretStorage } from './credentials'

const fakeStorage: SecretStorage = {
  isEncryptionAvailable: () => true,
  encryptString: (plain) => Buffer.from(`enc:${plain}`),
  decryptString: (buf) => buf.toString().replace(/^enc:/, ''),
}

describe('databasePassword', () => {
  it('creates one password, stores it encrypted, and reuses it', () => {
    const file = join(mkdtempSync(join(tmpdir(), 'wa-cred-')), 'sub', 'db-credentials.bin')

    const first = databasePassword(file, fakeStorage)
    const second = databasePassword(file, fakeStorage)

    expect(first).toHaveLength(32)
    expect(second).toBe(first)
    expect(existsSync(file)).toBe(true)
    expect(readFileSync(file).toString()).toBe(`enc:${first}`)
  })

  it('refuses to store the password without OS encryption', () => {
    const storage = { ...fakeStorage, isEncryptionAvailable: () => false }

    expect(() => databasePassword(join(tmpdir(), 'x.bin'), storage)).toThrow(/secure storage/)
  })
})

describe('newSessionToken', () => {
  it('is long and random', () => {
    expect(newSessionToken()).toHaveLength(43)
    expect(newSessionToken()).not.toBe(newSessionToken())
  })
})
