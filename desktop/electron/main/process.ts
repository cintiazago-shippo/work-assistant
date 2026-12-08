import { execFile } from 'node:child_process'

export interface RunResult {
  code: number
  stdout: string
  stderr: string
}

/** Runs a command without a shell. Injected everywhere so tests can fake it. */
export type Run = (
  command: string,
  args: string[],
  options?: { env?: NodeJS.ProcessEnv; timeoutMs?: number },
) => Promise<RunResult>

export function createRun(baseEnv: NodeJS.ProcessEnv): Run {
  return (command, args, options = {}) =>
    new Promise((resolve) => {
      execFile(
        command,
        args,
        {
          env: { ...baseEnv, ...options.env },
          timeout: options.timeoutMs ?? 120_000,
          maxBuffer: 10 * 1024 * 1024,
        },
        (error, stdout, stderr) => {
          const code = error === null ? 0 : typeof error.code === 'number' ? error.code : 127 // not found
          resolve({ code, stdout: String(stdout), stderr: String(stderr || error?.message || '') })
        },
      )
    })
}

export const sleep = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms))
