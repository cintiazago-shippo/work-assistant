import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { ClaudeStatus } from './api'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const CLI = { cli_path: '/opt/homebrew/bin/claude', cli_version: '2.1.9 (Claude Code)' }
let status: ClaudeStatus
const saved: string[] = []

beforeEach(() => {
  saved.length = 0
  status = { connected: false, source: null, kind: null, ...CLI }
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname
    if (path === '/api/v1/agents/claude') return json(status)
    if (path === '/api/v1/agents/claude/token' && request.method === 'PUT') {
      const { token } = (await request.json()) as { token: string }
      if (!token.startsWith('sk-ant-')) {
        return json(
          {
            status: 422,
            code: 'INVALID_VALUE',
            title: 'Invalid',
            type: 'x',
            detail: 'not a token',
          },
          422,
        )
      }
      saved.push(token)
      status = { connected: true, source: 'keychain', kind: 'oauth_token', ...CLI }
      return json(status)
    }
    if (path === '/api/v1/agents/claude/token' && request.method === 'DELETE') {
      status = { connected: false, source: null, kind: null, ...CLI }
      return json(status)
    }
    if (path === '/api/v1/agents/claude:test') {
      return json({ ok: true, message: 'Claude answered.', model: 'claude-sonnet-4-5' })
    }
    if (path === '/api/v1/mcp_server') return json({ url: 'u', tools: [], stdio_command: 's' })
    if (path === '/api/v1/integrations/incident-sources') return json([])
    return json({ status: 'ok', version: '0.1.0', database: 'ok' })
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
})

describe('Settings → Claude (M2-D1)', () => {
  it('connects with the setup token, tests and removes it', async () => {
    renderShell([featureModule], '/settings')

    expect(await screen.findByText('Not connected')).toBeInTheDocument()
    expect(screen.getByText(/claude setup-token/)).toBeInTheDocument()
    expect(screen.getByText(/2\.1\.9 \(Claude Code\)/)).toBeInTheDocument()

    await userEvent.type(screen.getByLabelText('Claude token'), 'sk-ant-oat01-secret')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))

    expect(
      await screen.findByText('Connected with your Claude Code login, saved in the Keychain'),
    ).toBeInTheDocument()
    expect(saved).toEqual(['sk-ant-oat01-secret'])
    expect(screen.queryByLabelText('Claude token')).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Test connection' }))
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Claude answered. (claude-sonnet-4-5)',
    )

    await userEvent.click(screen.getByRole('button', { name: 'Remove' }))
    expect(await screen.findByText('Not connected')).toBeInTheDocument()
  })

  it('explains a wrong token', async () => {
    renderShell([featureModule], '/settings')

    await userEvent.type(await screen.findByLabelText('Claude token'), 'hello')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
  })

  it('warns when Claude Code is not installed', async () => {
    status = { connected: false, source: null, kind: null, cli_path: null, cli_version: null }
    renderShell([featureModule], '/settings')

    expect(await screen.findByText(/Claude Code is not installed/)).toBeInTheDocument()
  })
})
