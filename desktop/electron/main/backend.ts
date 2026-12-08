import { type ChildProcess, spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { createServer } from 'node:net'
import { dirname, join } from 'node:path'

import { sleep } from './process'

export interface BackendCommand {
  command: string
  args: string[]
  cwd: string
}

/**
 * How to start the backend: in development through `uv` from the repo's backend/ folder;
 * in the packaged app, the bundled executable (slice S0.11).
 */
export function backendCommand(options: {
  isPackaged: boolean
  appPath: string
  resourcesPath: string
  /** WA_BACKEND_DIR: explicit backend/ folder (development). */
  backendDir?: string | undefined
}): BackendCommand {
  if (options.isPackaged) {
    const dir = join(options.resourcesPath, 'backend')
    return { command: join(dir, 'work-assistant-server'), args: [], cwd: dir }
  }
  const backendDir = options.backendDir ?? findBackendDir(options.appPath)
  if (backendDir === null || !existsSync(join(backendDir, 'pyproject.toml'))) {
    throw new Error(
      `Backend not found near ${options.appPath}. Set WA_BACKEND_DIR to the repo's backend/ folder.`,
    )
  }
  return { command: 'uv', args: ['run', 'work-assistant-server'], cwd: backendDir }
}

/** The repo's backend/ folder, searching up from the app path (desktop/ or desktop/out/). */
export function findBackendDir(start: string, maxLevels = 4): string | null {
  let dir = start
  for (let i = 0; i <= maxLevels; i++) {
    const candidate = join(dir, 'backend')
    if (existsSync(join(candidate, 'pyproject.toml'))) return candidate
    const parent = dirname(dir)
    if (parent === dir) break
    dir = parent
  }
  return null
}

export function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.unref()
    server.on('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const address = server.address()
      server.close(() =>
        address && typeof address === 'object'
          ? resolve(address.port)
          : reject(new Error('no port')),
      )
    })
  })
}

export async function waitForHealth(
  apiBaseUrl: string,
  token: string,
  options: {
    timeoutMs?: number
    pollMs?: number
    isAlive?: () => boolean
    fetchFn?: typeof fetch
  } = {},
): Promise<void> {
  const { timeoutMs = 60_000, pollMs = 250, isAlive = () => true, fetchFn = fetch } = options
  const deadline = Date.now() + timeoutMs
  let lastError = 'no response'
  while (Date.now() < deadline) {
    if (!isAlive()) throw new Error('The backend exited during startup')
    try {
      const response = await fetchFn(`${apiBaseUrl}/health`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (response.ok) return
      lastError = `HTTP ${response.status}`
    } catch (error) {
      lastError = String(error)
    }
    await sleep(pollMs)
  }
  throw new Error(`The backend did not start in time (${lastError})`)
}

export type BackendExit = { code: number | null; signal: NodeJS.Signals | null; stderrTail: string }

/** One backend process. Keeps the end of stderr to explain crashes. */
export class BackendProcess {
  private child: ChildProcess | null = null
  private stderrTail = ''
  private exitListeners: ((exit: BackendExit) => void)[] = []

  start(cmd: BackendCommand, env: NodeJS.ProcessEnv): void {
    this.stderrTail = ''
    const child = spawn(cmd.command, cmd.args, {
      cwd: cmd.cwd,
      env,
      stdio: ['ignore', 'inherit', 'pipe'],
    })
    child.stderr?.on('data', (chunk: Buffer) => {
      process.stderr.write(chunk)
      this.stderrTail = (this.stderrTail + chunk.toString()).slice(-4000)
    })
    child.on('exit', (code, signal) => {
      if (this.child === child) this.child = null
      for (const listener of this.exitListeners)
        listener({ code, signal, stderrTail: this.stderrTail })
    })
    child.on('error', (error) => {
      this.stderrTail += `\n${error.message}`
    })
    this.child = child
  }

  get running(): boolean {
    return this.child !== null && this.child.exitCode === null
  }

  onExit(listener: (exit: BackendExit) => void): void {
    this.exitListeners.push(listener)
  }

  /** SIGTERM, then SIGKILL after `graceMs`. */
  async stop(graceMs = 8_000): Promise<void> {
    const child = this.child
    if (!child || child.exitCode !== null) return
    const exited = new Promise<void>((resolve) => child.once('exit', () => resolve()))
    child.kill('SIGTERM')
    const timeout = sleep(graceMs).then(() => 'timeout' as const)
    if ((await Promise.race([exited, timeout])) === 'timeout') child.kill('SIGKILL')
    await exited
  }
}

/** Allows `limit` restarts per `windowMs`; beyond that the crash is reported to the user. */
export class RestartBudget {
  private restarts: number[] = []

  constructor(
    private readonly limit = 3,
    private readonly windowMs = 5 * 60_000,
    private readonly now: () => number = Date.now,
  ) {}

  tryConsume(): boolean {
    const t = this.now()
    this.restarts = this.restarts.filter((r) => t - r < this.windowMs)
    if (this.restarts.length >= this.limit) return false
    this.restarts.push(t)
    return true
  }
}
