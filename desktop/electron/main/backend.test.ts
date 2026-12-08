import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

import { backendCommand, findBackendDir, freePort, RestartBudget, waitForHealth } from './backend'

describe('backendCommand', () => {
  const repo = mkdtempSync(join(tmpdir(), 'wa-repo-'))
  mkdirSync(join(repo, 'backend'))
  writeFileSync(join(repo, 'backend', 'pyproject.toml'), '')
  mkdirSync(join(repo, 'desktop', 'out'), { recursive: true })

  it('finds backend/ from desktop/ or desktop/out/ in development', () => {
    expect(findBackendDir(join(repo, 'desktop'))).toBe(join(repo, 'backend'))
    expect(findBackendDir(join(repo, 'desktop', 'out'))).toBe(join(repo, 'backend'))
    expect(
      backendCommand({
        isPackaged: false,
        appPath: join(repo, 'desktop', 'out'),
        resourcesPath: '',
      }),
    ).toEqual({ command: 'uv', args: ['run', 'work-assistant-server'], cwd: join(repo, 'backend') })
  })

  it('uses the bundled executable when packaged', () => {
    expect(
      backendCommand({
        isPackaged: true,
        appPath: '',
        resourcesPath: '/Applications/WA/Resources',
      }),
    ).toEqual({
      command: '/Applications/WA/Resources/backend/work-assistant-server',
      args: [],
      cwd: '/Applications/WA/Resources/backend',
    })
  })

  it('explains how to fix a missing backend', () => {
    expect(() =>
      backendCommand({
        isPackaged: false,
        appPath: tmpdir(),
        resourcesPath: '',
        backendDir: '/nope',
      }),
    ).toThrow(/WA_BACKEND_DIR/)
  })
})

describe('waitForHealth', () => {
  it('polls until the backend answers, sending the token', async () => {
    const seen: string[] = []
    let calls = 0
    const fetchFn = (async (_url: string, init?: RequestInit) => {
      seen.push(new Headers(init?.headers).get('Authorization') ?? '')
      calls += 1
      if (calls < 3) throw new Error('ECONNREFUSED')
      return new Response('{}', { status: 200 })
    }) as typeof fetch

    await waitForHealth('http://127.0.0.1:1/api/v1', 'tok', { pollMs: 1, fetchFn })

    expect(calls).toBe(3)
    expect(seen.every((h) => h === 'Bearer tok')).toBe(true)
  })

  it('fails fast when the process died', async () => {
    const fetchFn = (async () => {
      throw new Error('refused')
    }) as typeof fetch

    await expect(
      waitForHealth('http://x', 't', { pollMs: 1, fetchFn, isAlive: () => false }),
    ).rejects.toThrow(/exited/)
  })

  it('times out', async () => {
    const fetchFn = (async () => new Response('', { status: 503 })) as typeof fetch

    await expect(
      waitForHealth('http://x', 't', { pollMs: 1, timeoutMs: 10, fetchFn }),
    ).rejects.toThrow(/HTTP 503/)
  })
})

describe('RestartBudget', () => {
  it('allows 3 restarts per 5 minutes', () => {
    let now = 0
    const budget = new RestartBudget(3, 5 * 60_000, () => now)

    expect([budget.tryConsume(), budget.tryConsume(), budget.tryConsume()]).toEqual([
      true,
      true,
      true,
    ])
    expect(budget.tryConsume()).toBe(false)

    now += 5 * 60_000
    expect(budget.tryConsume()).toBe(true)
  })
})

describe('freePort', () => {
  it('returns a usable local port', async () => {
    const port = await freePort()
    expect(port).toBeGreaterThan(1023)
  })
})
