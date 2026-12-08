import { homedir } from 'node:os'
import { delimiter, join } from 'node:path'

/** Postgres container managed by the app (specs/adr/0003-postgres-local.md). */
export const DATABASE = {
  container: 'work-assistant-db',
  image: 'pgvector/pgvector:pg16',
  volume: 'work_assistant_pgdata',
  /** Host port, bound to 127.0.0.1 only. Unusual on purpose: avoids clashing with other Postgres servers. */
  hostPort: 54329,
  user: 'work_assistant',
  database: 'work_assistant',
} as const

export function databaseUrl(password: string): string {
  const { user, hostPort, database } = DATABASE
  return `postgresql+psycopg://${user}:${encodeURIComponent(password)}@127.0.0.1:${hostPort}/${database}`
}

/**
 * Apps opened from Finder get a minimal PATH (/usr/bin:/bin...), so `docker` and `uv` are not
 * found. Add the usual install locations.
 */
export function extendedPath(current = process.env.PATH ?? ''): string {
  const extra = [
    '/usr/local/bin',
    '/opt/homebrew/bin',
    '/Applications/Docker.app/Contents/Resources/bin',
    join(homedir(), '.docker', 'bin'),
    join(homedir(), '.local', 'bin'),
    join(homedir(), '.cargo', 'bin'),
  ]
  const parts = current.split(delimiter).filter(Boolean)
  for (const dir of extra) if (!parts.includes(dir)) parts.push(dir)
  return parts.join(delimiter)
}

export const DOCKER_DOWNLOAD_URL = 'https://www.docker.com/products/docker-desktop/'
