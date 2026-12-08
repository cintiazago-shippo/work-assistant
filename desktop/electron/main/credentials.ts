import { randomBytes } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'

/** The subset of Electron's `safeStorage` we use (OS keychain-backed encryption). */
export interface SecretStorage {
  isEncryptionAvailable(): boolean
  encryptString(plain: string): Buffer
  decryptString(encrypted: Buffer): string
}

/**
 * Returns the database password, creating and storing one on first launch.
 * Stored encrypted with the OS keychain (SEC-NFR-02); never in plain text.
 */
export function databasePassword(file: string, storage: SecretStorage): string {
  if (!storage.isEncryptionAvailable()) {
    throw new Error('OS secure storage is not available to protect the database password')
  }
  if (existsSync(file)) return storage.decryptString(readFileSync(file))

  const password = randomBytes(24).toString('base64url')
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, storage.encryptString(password), { mode: 0o600 })
  return password
}

/** Random per-launch token shared by the main process, the backend and the renderer. */
export function newSessionToken(): string {
  return randomBytes(32).toString('base64url')
}
