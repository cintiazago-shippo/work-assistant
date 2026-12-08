import { DATABASE } from './config'
import { type Run, sleep } from './process'

export type DockerState = 'ready' | 'not-installed' | 'not-running'

export async function dockerState(run: Run): Promise<DockerState> {
  const version = await run('docker', ['--version'], { timeoutMs: 10_000 })
  if (version.code !== 0) return 'not-installed'
  const info = await run('docker', ['info', '--format', '{{.ServerVersion}}'], {
    timeoutMs: 20_000,
  })
  return info.code === 0 ? 'ready' : 'not-running'
}

export class DatabaseError extends Error {}

type Progress = (step: 'downloading-database' | 'starting-database', detail?: string) => void

/**
 * Makes sure the app's Postgres container exists, runs and accepts connections.
 * Idempotent: safe to call on every launch.
 */
export async function ensureDatabase(
  run: Run,
  password: string,
  progress: Progress,
  options: { readyTimeoutMs?: number; pollMs?: number } = {},
): Promise<void> {
  const { container, image, volume, hostPort, user, database } = DATABASE
  const readyTimeoutMs = options.readyTimeoutMs ?? 90_000
  const pollMs = options.pollMs ?? 1_000

  const inspect = await run('docker', ['inspect', '--format', '{{.State.Running}}', container])
  if (inspect.code !== 0) {
    if ((await run('docker', ['image', 'inspect', image])).code !== 0) {
      progress('downloading-database', image)
      const pull = await run('docker', ['pull', image], { timeoutMs: 15 * 60_000 })
      if (pull.code !== 0) throw new DatabaseError(`Could not download ${image}: ${pull.stderr}`)
    }
    progress('starting-database', 'creating container')
    // `-e NAME` without a value takes it from this process's environment, so the password
    // never appears on a command line.
    const create = await run(
      'docker',
      [
        'run',
        '--detach',
        '--name',
        container,
        '--restart',
        'unless-stopped',
        '--publish',
        `127.0.0.1:${hostPort}:5432`,
        '--volume',
        `${volume}:/var/lib/postgresql/data`,
        '--env',
        `POSTGRES_USER=${user}`,
        '--env',
        `POSTGRES_DB=${database}`,
        '--env',
        'POSTGRES_PASSWORD',
        image,
      ],
      { env: { POSTGRES_PASSWORD: password } },
    )
    if (create.code !== 0)
      throw new DatabaseError(`Could not create the database: ${create.stderr}`)
  } else if (inspect.stdout.trim() !== 'true') {
    progress('starting-database', 'starting container')
    const start = await run('docker', ['start', container])
    if (start.code !== 0) throw new DatabaseError(`Could not start the database: ${start.stderr}`)
  }

  progress('starting-database', 'waiting for Postgres')
  const deadline = Date.now() + readyTimeoutMs
  while (Date.now() < deadline) {
    const ready = await run('docker', ['exec', container, 'pg_isready', '-U', user, '-d', database])
    if (ready.code === 0) return
    await sleep(pollMs)
  }
  throw new DatabaseError('The database did not become ready in time')
}
