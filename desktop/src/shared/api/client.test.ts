import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError, unwrap } from './client'
import { useConnection } from './connection'

const json = (body: object, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), {
    ...init,
    headers: { 'content-type': 'application/json', ...init.headers },
  })

beforeEach(() => {
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:4242/api/v1', token: 'tok' } })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

describe('api client', () => {
  it('calls the backend with the session token and returns typed data', async () => {
    const seen: Request[] = []
    vi.stubGlobal('fetch', async (request: Request) => {
      seen.push(request)
      return json({ status: 'ok', version: '0.1.0', database: 'ok' })
    })

    const health = await unwrap(api().GET('/api/v1/health'))

    expect(health.database).toBe('ok')
    expect(seen[0]?.url).toBe('http://127.0.0.1:4242/api/v1/health')
    expect(seen[0]?.headers.get('Authorization')).toBe('Bearer tok')
  })

  it('turns problem responses into ApiError with the code', async () => {
    vi.stubGlobal('fetch', async () =>
      json(
        { type: 'x', title: 'Not found', status: 404, code: 'NOT_FOUND', detail: 'no such todo' },
        { status: 404, headers: { 'content-type': 'application/problem+json' } },
      ),
    )

    const error = await unwrap(api().GET('/api/v1/health')).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).problem.code).toBe('NOT_FOUND')
    expect((error as ApiError).message).toBe('no such todo')
  })

  it('reports non-problem failures as HTTP_ERROR', async () => {
    vi.stubGlobal(
      'fetch',
      async () => new Response('oops', { status: 502, statusText: 'Bad Gateway' }),
    )

    const error = (await unwrap(api().GET('/api/v1/health')).catch((e: unknown) => e)) as ApiError

    expect(error.problem).toMatchObject({ status: 502, code: 'HTTP_ERROR' })
  })

  it('follows a new backend address after a restart', async () => {
    const urls: string[] = []
    vi.stubGlobal('fetch', async (request: Request) => {
      urls.push(request.url)
      return json({ status: 'ok', version: '0.1.0', database: 'ok' })
    })
    await unwrap(api().GET('/api/v1/health'))

    useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:5151/api/v1', token: 't2' } })
    await unwrap(api().GET('/api/v1/health'))

    expect(urls).toEqual([
      'http://127.0.0.1:4242/api/v1/health',
      'http://127.0.0.1:5151/api/v1/health',
    ])
  })

  it('refuses to call before the backend is ready', () => {
    useConnection.setState({ backend: null })

    expect(() => api()).toThrow(/not ready/)
  })
})
