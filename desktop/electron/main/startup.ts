import type { BackendInfo, StartupStatus } from '../shared/bridge'
import type { BackendCommand, BackendExit, waitForHealth } from './backend'
import { databaseUrl } from './config'
import { DatabaseError, dockerState, ensureDatabase } from './docker'
import type { Run } from './process'

export interface BackendRunner {
  start(cmd: BackendCommand, env: NodeJS.ProcessEnv): void
  stop(): Promise<void>
  readonly running: boolean
  onExit(listener: (exit: BackendExit) => void): void
}

export interface StartupDeps {
  run: Run
  backend: BackendRunner
  backendCommand: () => BackendCommand
  freePort: () => Promise<number>
  sessionToken: () => string
  databasePassword: () => string
  waitForHealth: typeof waitForHealth
  restartAllowed: () => boolean
  /** Use this database instead of the managed container (development: `make db-up`). */
  databaseUrlOverride?: string | undefined
  /** IANA timezone of the OS, for day boundaries in the backend. */
  timezone: string
  /** Origins the backend accepts (the renderer's). */
  allowedOrigins: string[]
  baseEnv: NodeJS.ProcessEnv
  log: (message: string) => void
}

/**
 * Docker → database → backend → health, reporting each step to the renderer
 * (specs/01-architecture.md §6). Restarts the backend if it crashes, within a budget.
 */
export class Startup {
  private current: StartupStatus = { state: 'starting', step: 'checking-docker' }
  private listeners: ((status: StartupStatus) => void)[] = []
  private inFlight: Promise<void> | null = null
  private backendInfo: { info: BackendInfo; port: number } | null = null
  private stopping = false

  constructor(private readonly deps: StartupDeps) {
    deps.backend.onExit((exit) => void this.onBackendExit(exit))
  }

  get status(): StartupStatus {
    return this.current
  }

  onStatus(listener: (status: StartupStatus) => void): () => void {
    this.listeners.push(listener)
    return () => {
      this.listeners = this.listeners.filter((l) => l !== listener)
    }
  }

  /** Runs the sequence; concurrent calls share the same run. */
  start(): Promise<void> {
    this.inFlight ??= this.sequence().finally(() => {
      this.inFlight = null
    })
    return this.inFlight
  }

  async stop(): Promise<void> {
    this.stopping = true
    await this.deps.backend.stop()
  }

  private set(status: StartupStatus): void {
    this.current = status
    for (const listener of this.listeners) listener(status)
  }

  private async sequence(): Promise<void> {
    try {
      const url = await this.prepareDatabase()
      if (url === null) return
      await this.startBackend(url)
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      this.deps.log(`startup failed: ${message}`)
      this.set({ state: 'failed', message })
    }
  }

  private async prepareDatabase(): Promise<string | null> {
    if (this.deps.databaseUrlOverride) return this.deps.databaseUrlOverride

    this.set({ state: 'starting', step: 'checking-docker' })
    const docker = await dockerState(this.deps.run)
    if (docker === 'not-installed') {
      this.set({ state: 'docker-not-installed' })
      return null
    }
    if (docker === 'not-running') {
      this.set({ state: 'docker-not-running' })
      return null
    }
    const password = this.deps.databasePassword()
    await ensureDatabase(this.deps.run, password, (step, detail) =>
      this.set({ state: 'starting', step, ...(detail ? { detail } : {}) }),
    )
    return databaseUrl(password)
  }

  private async startBackend(databaseUrlValue: string): Promise<void> {
    this.set({ state: 'starting', step: 'starting-backend' })
    // Keep port and token across restarts so the renderer's connection details stay valid.
    if (this.backendInfo === null) {
      const port = await this.deps.freePort()
      const info = {
        apiBaseUrl: `http://127.0.0.1:${port}/api/v1`,
        token: this.deps.sessionToken(),
      }
      this.backendInfo = { info, port }
    }
    const { info, port } = this.backendInfo
    this.deps.backend.start(this.deps.backendCommand(), {
      ...this.deps.baseEnv,
      WA_PORT: String(port),
      WA_SESSION_TOKEN: info.token,
      WA_DATABASE_URL: databaseUrlValue,
      WA_TIMEZONE: this.deps.timezone,
      WA_ALLOWED_ORIGINS: JSON.stringify(this.deps.allowedOrigins),
    })
    await this.deps.waitForHealth(info.apiBaseUrl, info.token, {
      isAlive: () => this.deps.backend.running,
    })
    this.set({ state: 'ready', backend: info })
  }

  private async onBackendExit(exit: BackendExit): Promise<void> {
    if (this.stopping || this.current.state !== 'ready') return
    this.deps.log(`backend exited (code ${exit.code}, signal ${exit.signal})`)
    if (!this.deps.restartAllowed()) {
      this.set({
        state: 'failed',
        message: `The backend keeps stopping unexpectedly.\n${exit.stderrTail.slice(-1500)}`,
      })
      return
    }
    await this.start()
  }
}

export { DatabaseError }
