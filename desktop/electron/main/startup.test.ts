import { describe, expect, it, vi } from 'vitest'

import type { StartupStatus } from '../shared/bridge'
import type { BackendExit } from './backend'
import type { RunResult } from './process'
import { type BackendRunner, Startup, type StartupDeps } from './startup'

class FakeBackend implements BackendRunner {
  started: NodeJS.ProcessEnv[] = []
  running = false
  private listeners: ((exit: BackendExit) => void)[] = []

  start(_cmd: unknown, env: NodeJS.ProcessEnv): void {
    this.started.push(env)
    this.running = true
  }
  async stop(): Promise<void> {
    this.running = false
  }
  onExit(listener: (exit: BackendExit) => void): void {
    this.listeners.push(listener)
  }
  crash(): void {
    this.running = false
    for (const l of this.listeners) l({ code: 1, signal: null, stderrTail: 'Traceback: boom' })
  }
}

const ok = (stdout = ''): RunResult => ({ code: 0, stdout, stderr: '' })

function setup(overrides: Partial<StartupDeps> = {}) {
  const backend = new FakeBackend()
  const deps: StartupDeps = {
    run: async (_c, args) => (args[0] === 'inspect' ? ok('true') : ok('27')),
    backend,
    backendCommand: () => ({
      command: 'uv',
      args: ['run', 'work-assistant-server'],
      cwd: '/repo/backend',
    }),
    freePort: async () => 51234,
    sessionToken: () => 'token-123',
    databasePassword: () => 'pw',
    waitForHealth: async () => {},
    restartAllowed: () => true,
    timezone: 'America/Sao_Paulo',
    allowedOrigins: ['app://work-assistant'],
    baseEnv: { PATH: '/usr/bin' },
    log: () => {},
    ...overrides,
  }
  const startup = new Startup(deps)
  const statuses: StartupStatus[] = []
  startup.onStatus((s) => statuses.push(s))
  return { startup, backend, statuses }
}

describe('Startup', () => {
  it('goes docker -> database -> backend -> ready and passes settings to the backend', async () => {
    const { startup, backend, statuses } = setup()

    await startup.start()

    expect(statuses.map((s) => (s.state === 'starting' ? s.step : s.state))).toEqual([
      'checking-docker',
      'starting-database',
      'starting-backend',
      'ready',
    ])
    expect(startup.status).toEqual({
      state: 'ready',
      backend: { apiBaseUrl: 'http://127.0.0.1:51234/api/v1', token: 'token-123' },
    })
    const env = backend.started[0]
    expect(env).toMatchObject({
      WA_PORT: '51234',
      WA_SESSION_TOKEN: 'token-123',
      WA_TIMEZONE: 'America/Sao_Paulo',
      WA_ALLOWED_ORIGINS: '["app://work-assistant"]',
      PATH: '/usr/bin',
    })
    expect(env?.['WA_DATABASE_URL']).toBe(
      'postgresql+psycopg://work_assistant:pw@127.0.0.1:54329/work_assistant',
    )
  })

  it('uses WA_DATABASE_URL without touching Docker', async () => {
    const run = vi.fn()
    const { startup, backend } = setup({ run, databaseUrlOverride: 'postgresql+psycopg://dev' })

    await startup.start()

    expect(run).not.toHaveBeenCalled()
    expect(backend.started[0]?.['WA_DATABASE_URL']).toBe('postgresql+psycopg://dev')
  })

  it('asks for Docker when it is missing or stopped, and retries', async () => {
    let installed = false
    const { startup } = setup({
      run: async (_c, args) =>
        args[0] === '--version' && !installed
          ? { code: 127, stdout: '', stderr: 'not found' }
          : args[0] === 'inspect'
            ? ok('true')
            : ok(),
    })

    await startup.start()
    expect(startup.status).toEqual({ state: 'docker-not-installed' })

    installed = true
    await startup.start()
    expect(startup.status.state).toBe('ready')
  })

  it('reports failures with their message', async () => {
    const { startup } = setup({
      waitForHealth: async () => {
        throw new Error('The backend exited during startup')
      },
    })

    await startup.start()

    expect(startup.status).toEqual({
      state: 'failed',
      message: 'The backend exited during startup',
    })
  })

  it('restarts a crashed backend with the same port and token', async () => {
    const { startup, backend } = setup()
    await startup.start()

    backend.crash()
    await vi.waitFor(() => expect(backend.started).toHaveLength(2))

    expect(backend.started[1]?.['WA_PORT']).toBe('51234')
    expect(backend.started[1]?.['WA_SESSION_TOKEN']).toBe('token-123')
    await vi.waitFor(() => expect(startup.status.state).toBe('ready'))
  })

  it('stops restarting when the budget is spent', async () => {
    const { startup, backend } = setup({ restartAllowed: () => false })
    await startup.start()

    backend.crash()

    await vi.waitFor(() => expect(startup.status.state).toBe('failed'))
    expect(startup.status).toMatchObject({ message: expect.stringContaining('Traceback: boom') })
  })

  it('does not restart after a deliberate stop', async () => {
    const { startup, backend } = setup()
    await startup.start()

    await startup.stop()
    backend.crash()

    expect(backend.started).toHaveLength(1)
  })
})
