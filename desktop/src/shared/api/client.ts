import { useConnection } from './connection'

/** RFC 9457 problem returned by the backend (specs/05-api-conventions.md). */
export interface Problem {
  type: string
  title: string
  status: number
  code: string
  detail?: string
}

export class ApiError extends Error {
  constructor(readonly problem: Problem) {
    super(problem.detail ?? problem.title)
  }
}

/**
 * Calls the local backend with the session token. Replaced by the generated typed client
 * in slice S0.9.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const backend = useConnection.getState().backend
  if (!backend) throw new Error('backend is not ready')

  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${backend.token}`)
  if (init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const response = await fetch(`${backend.apiBaseUrl}${path}`, { ...init, headers })

  if (!response.ok) {
    const isProblem = response.headers.get('content-type')?.includes('problem+json')
    const problem: Problem = isProblem
      ? await response.json()
      : {
          type: 'about:blank',
          title: response.statusText,
          status: response.status,
          code: 'HTTP_ERROR',
        }
    throw new ApiError(problem)
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T)
}
