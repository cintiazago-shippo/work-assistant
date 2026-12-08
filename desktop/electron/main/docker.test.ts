import { describe, expect, it } from 'vitest'

import { DATABASE } from './config'
import { DatabaseError, dockerState, ensureDatabase } from './docker'
import type { Run, RunResult } from './process'

type Call = { command: string; args: string[]; env?: NodeJS.ProcessEnv }

/** Fake `docker` CLI: answers by the first argument(s). */
function fakeRun(answers: Record<string, RunResult | RunResult[]>): { run: Run; calls: Call[] } {
  const calls: Call[] = []
  const run: Run = async (command, args, options) => {
    calls.push({ command, args, env: options?.env })
    const key = [args[0], args[1]].filter(Boolean).join(' ')
    const answer = answers[key] ?? answers[args[0] ?? ''] ?? { code: 0, stdout: '', stderr: '' }
    if (Array.isArray(answer)) return answer.shift() ?? { code: 0, stdout: '', stderr: '' }
    return answer
  }
  return { run, calls }
}

const ok = (stdout = ''): RunResult => ({ code: 0, stdout, stderr: '' })
const fail = (stderr = 'error', code = 1): RunResult => ({ code, stdout: '', stderr })

describe('dockerState', () => {
  it('detects a missing docker CLI', async () => {
    const { run } = fakeRun({ '--version': fail('not found', 127) })
    expect(await dockerState(run)).toBe('not-installed')
  })

  it('detects a stopped Docker engine', async () => {
    const { run } = fakeRun({ '--version': ok('Docker 27'), info: fail('Cannot connect') })
    expect(await dockerState(run)).toBe('not-running')
  })

  it('is ready when the engine answers', async () => {
    const { run } = fakeRun({ '--version': ok('Docker 27'), info: ok('27.0.1') })
    expect(await dockerState(run)).toBe('ready')
  })
})

describe('ensureDatabase', () => {
  it('pulls the image and creates the container on first launch, without the password on the command line', async () => {
    const { run, calls } = fakeRun({
      inspect: fail('No such object'),
      'image inspect': fail('No such image'),
      pull: ok(),
      run: ok('abc123'),
      exec: ok(),
    })
    const steps: string[] = []

    await ensureDatabase(run, 's3cret', (step) => steps.push(step), { pollMs: 1 })

    const create = calls.find((c) => c.args[0] === 'run')
    expect(create).toBeDefined()
    expect(create?.args).toContain(`127.0.0.1:${DATABASE.hostPort}:5432`)
    expect(create?.args).toContain(`${DATABASE.volume}:/var/lib/postgresql/data`)
    expect(create?.args.join(' ')).not.toContain('s3cret')
    expect(create?.env).toEqual({ POSTGRES_PASSWORD: 's3cret' })
    expect(steps).toEqual(['downloading-database', 'starting-database', 'starting-database'])
  })

  it('starts an existing stopped container', async () => {
    const { run, calls } = fakeRun({ inspect: ok('false\n'), start: ok(), exec: ok() })

    await ensureDatabase(run, 'pw', () => {}, { pollMs: 1 })

    expect(calls.map((c) => c.args[0])).toEqual(['inspect', 'start', 'exec'])
  })

  it('waits until Postgres accepts connections', async () => {
    const { run, calls } = fakeRun({ inspect: ok('true'), exec: [fail(), fail(), ok()] })

    await ensureDatabase(run, 'pw', () => {}, { pollMs: 1 })

    expect(calls.filter((c) => c.args[0] === 'exec')).toHaveLength(3)
  })

  it('gives up when Postgres never becomes ready', async () => {
    const { run } = fakeRun({ inspect: ok('true'), exec: fail() })

    await expect(
      ensureDatabase(run, 'pw', () => {}, { pollMs: 1, readyTimeoutMs: 20 }),
    ).rejects.toBeInstanceOf(DatabaseError)
  })

  it('reports a failed download', async () => {
    const { run } = fakeRun({
      inspect: fail(),
      'image inspect': fail(),
      pull: fail('network down'),
    })

    await expect(ensureDatabase(run, 'pw', () => {})).rejects.toThrow(/network down/)
  })
})
