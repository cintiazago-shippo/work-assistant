import createClient, { type Client } from 'openapi-fetch'

import { useConnection } from './connection'
import type { paths, SchemaProblem } from './schema'

/** RFC 9457 problem returned by the backend (specs/05-api-conventions.md). */
export type Problem = SchemaProblem

export class ApiError extends Error {
  constructor(readonly problem: Problem) {
    super(problem.detail ?? problem.title)
    this.name = 'ApiError'
  }
}

let cached: { key: string; client: Client<paths> } | null = null

/**
 * Typed client for the local backend, generated from its OpenAPI schema (`make gen-api`).
 * Paths, parameters and responses are checked at compile time:
 *
 *     const health = await unwrap(api().GET('/api/v1/health'))
 */
export function api(): Client<paths> {
  const backend = useConnection.getState().backend
  if (!backend) throw new Error('backend is not ready')
  const key = `${backend.apiBaseUrl}|${backend.token}`
  if (cached?.key !== key) {
    cached = {
      key,
      client: createClient<paths>({
        baseUrl: new URL(backend.apiBaseUrl).origin,
        headers: { Authorization: `Bearer ${backend.token}` },
        // Resolve fetch on each call (tests replace it).
        fetch: (request) => globalThis.fetch(request),
      }),
    }
  }
  return cached.client
}

/** Returns the data, or throws `ApiError` with the backend's problem details. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call
  if (error !== undefined || !response.ok) {
    throw new ApiError(asProblem(error, response))
  }
  return data as T
}

function asProblem(error: unknown, response: Response): Problem {
  if (typeof error === 'object' && error !== null && 'code' in error && 'status' in error) {
    return error as Problem
  }
  return {
    type: 'about:blank',
    title: response.statusText || 'Request failed',
    status: response.status,
    code: 'HTTP_ERROR',
  }
}
