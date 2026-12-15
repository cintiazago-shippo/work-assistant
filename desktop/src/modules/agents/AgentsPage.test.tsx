import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { WorkAssistantBridge } from '@/shared/bridge'
import type { EventEnvelope } from '@/shared/events/types'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { Approval, Run, RunLine } from './api'
import { describeTool } from './RunLog'

const listeners: ((event: EventEnvelope) => void)[] = []
vi.mock('@/shared/events/live', async (original) => ({
  ...(await original<typeof import('@/shared/events/live')>()),
  onDomainEvent: (listener: (event: EventEnvelope) => void) => {
    listeners.push(listener)
    return () => listeners.splice(listeners.indexOf(listener), 1)
  },
}))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const PROFILES = [
  {
    id: 'demo',
    name: 'Demo (no AI)',
    description: 'Scripted.',
    runtime: 'scripted',
    workspace: 'temp_dir',
    max_cost_usd: 1,
    mcp_servers: [],
  },
  {
    id: 'general',
    name: 'General agent',
    description: 'Works on a repository.',
    runtime: 'claude',
    workspace: 'git_worktree',
    max_cost_usd: 5,
    mcp_servers: ['github'],
  },
]

const PUSH: Approval = {
  id: 'a1',
  action: 'git push',
  reason: 'git push origin wa/x',
  tool: 'Bash',
  detail: 'git push origin wa/x',
  requested_at: '2026-12-09T15:00:00Z',
  decision: null,
  note: null,
  decided_at: null,
}

function run(id: string, extra: Partial<Run> = {}): Run {
  return {
    id,
    profile: 'general',
    title: `Run ${id}`,
    instructions: 'Do it',
    workspace: {
      kind: 'git_worktree',
      repo_path: '/r',
      base_branch: 'main',
      branch: 'wa/run-1',
      path: `/home/.work-assistant/worktrees/${id}`,
      extra_repos: [],
    },
    status: 'running',
    status_reason: null,
    approvals: [],
    cost_usd: 0.12,
    max_cost_usd: 5,
    turns: 3,
    summary: null,
    created_at: new Date().toISOString(),
    started_at: null,
    finished_at: null,
    version: 2,
    mcp_servers: [],
    context_docs: [],
    continues_id: null,
    resumed: false,
    ...extra,
  }
}

const LOG: RunLine[] = [
  { seq: 1, kind: 'status_changed', payload: { status: 'running' }, at: '2026-12-09T15:00:00Z' },
  {
    seq: 2,
    kind: 'message',
    payload: { text: 'Looking at the tests.' },
    at: '2026-12-09T15:00:01Z',
  },
  {
    seq: 3,
    kind: 'tool_call',
    payload: { tool: 'Bash', input: { command: 'pytest -q' } },
    at: '2026-12-09T15:00:02Z',
  },
  {
    seq: 4,
    kind: 'tool_result',
    payload: { tool: 'Bash', output: '3 passed' },
    at: '2026-12-09T15:00:03Z',
  },
  {
    seq: 5,
    kind: 'approval_resolved',
    payload: { decision: 'denied', by: 'policy', reason: 'force pushes are never allowed' },
    at: '2026-12-09T15:00:04Z',
  },
  {
    seq: 6,
    kind: 'warning',
    payload: { message: 'Working without the github MCP server: not set up.' },
    at: '2026-12-09T15:00:05Z',
  },
]

const NEWRELIC = {
  id: 'm1',
  name: 'newrelic',
  transport: 'http',
  command: null,
  args: [],
  cwd: null,
  url: 'https://mcp.newrelic.com/mcp/',
  env_names: [],
  header_names: [],
  oauth: false,
  oauth_client_id: null,
  oauth_scopes: null,
  token_source: null,
  read_only: false,
  source: 'claude_code_user',
  source_path: null,
  source_name: 'newrelic',
  enabled: true,
  status: 'connected',
  checked_at: '2026-12-09T15:00:00Z',
  error: null,
  tools: [{ name: 'run_nrql_query', description: '', read_only: true }],
  version: 2,
  created_at: '2026-12-09T15:00:00Z',
  updated_at: '2026-12-09T15:00:00Z',
}

let runs: Run[] = []
let calls: { method: string; path: string; body?: unknown }[] = []

beforeEach(() => {
  runs = []
  calls = []
  listeners.length = 0
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const path = decodeURIComponent(url.pathname)
    const body = request.method === 'POST' ? await request.json().catch(() => undefined) : undefined
    calls.push({ method: request.method, path, body })
    const find = (id: string) => {
      const run = runs.find((r) => r.id === id)
      if (!run) throw new Error(`unknown run ${id}`)
      return run
    }
    if (path === '/api/v1/agents/profiles') return json(PROFILES)
    if (path === '/api/v1/integrations/mcp-servers') return json([NEWRELIC])
    if (path === '/api/v1/agents/summary') {
      const waiting = runs.flatMap((r) => r.approvals).filter((a) => a.decision === null).length
      const active = runs.filter((r) => ['running', 'waiting_approval'].includes(r.status)).length
      return json({
        waiting_approvals: waiting,
        active_runs: active,
        queued_runs: 0,
        cost_today_usd: 0.1,
        daily_budget_usd: 80,
      })
    }
    if (path === '/api/v1/agents/runs' && request.method === 'GET') {
      const statuses = url.searchParams.getAll('status')
      return json({
        items: runs.filter((r) => statuses.length === 0 || statuses.includes(r.status)),
        next_cursor: null,
      })
    }
    if (path === '/api/v1/agents/runs' && request.method === 'POST') {
      const created = run(String(runs.length + 1), {
        title: 'Fix the flaky test',
        status: 'queued',
      })
      runs.unshift(created)
      return json(created, 201)
    }
    const log = /\/runs\/([^/:]+)\/log$/.exec(path)
    if (log) return json({ items: LOG })
    const answer = /\/runs\/([^/]+)\/approvals\/([^/:]+):answer$/.exec(path)
    if (answer) {
      const item = find(answer[1] ?? '')
      const decided = {
        ...item.approvals[0],
        decision: (body as { approved: boolean }).approved ? 'approved' : 'denied',
      }
      Object.assign(item, { approvals: [decided], status: 'running' })
      return json(item)
    }
    const action = /\/runs\/([^/:]+):(\w+)$/.exec(path)
    if (action) {
      const item = find(action[1] ?? '')
      if (action[2] === 'cancel') item.status = 'cancelled'
      if (action[2] === 'discard') item.workspace = { ...item.workspace, path: null }
      return json(item)
    }
    const single = /\/runs\/([^/:]+)$/.exec(path)
    if (single) return json(find(single[1] ?? ''))
    return json({ status: 'ok', version: '0.1.0', database: 'ok' })
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
  delete window.workAssistant
})

describe('Agents', () => {
  it('starts a run from the form and shows it', async () => {
    window.workAssistant = {
      platform: 'darwin',
      chooseFolder: async () => '/Users/cintia/dev/projects/api',
    } as unknown as WorkAssistantBridge
    renderShell([featureModule], '/agents')

    await userEvent.click(await screen.findByRole('button', { name: 'New agent run' }))
    const form = screen.getByRole('form', { name: 'New agent run' })
    await waitFor(() => expect(within(form).getByText(/Works on a repository/)).toBeInTheDocument())
    await userEvent.click(within(form).getByRole('button', { name: /Choose/ }))
    await userEvent.type(
      within(form).getByRole('textbox', { name: 'Instructions' }),
      'Fix the flaky test',
    )
    // M2-D13: the profile's servers are preselected; connected ones can be added.
    const servers = within(form).getByRole('group', { name: 'MCP servers' })
    expect(within(servers).getByRole('button', { name: /github · not set up/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await userEvent.click(await within(servers).findByRole('button', { name: /newrelic · 1 tool/ }))
    await userEvent.click(within(form).getByRole('button', { name: 'Start run' }))

    expect(await screen.findByRole('region', { name: 'Fix the flaky test' })).toBeInTheDocument()
    expect(calls).toContainEqual({
      method: 'POST',
      path: '/api/v1/agents/runs',
      body: {
        profile: 'general',
        instructions: 'Fix the flaky test',
        title: null,
        repo_path: '/Users/cintia/dev/projects/api',
        mcp_servers: ['github', 'newrelic'],
        resume: false,
      },
    })
  })

  it('the demo profile needs no repository', async () => {
    renderShell([featureModule], '/agents?new')
    const form = await screen.findByRole('form', { name: 'New agent run' })
    await waitFor(() => expect(within(form).getAllByRole('option')).toHaveLength(2))

    await userEvent.selectOptions(within(form).getByRole('combobox'), 'demo')

    expect(within(form).queryByText('Repository')).not.toBeInTheDocument()
  })

  it('shows the live log, and the approval card answers with a note', async () => {
    runs = [run('1', { status: 'waiting_approval', approvals: [PUSH], mcp_servers: ['newrelic'] })]
    renderShell([featureModule], '/agents?run=1')

    const view = await screen.findByRole('region', { name: 'Run 1' })
    expect(within(view).getByText('Waiting for you')).toBeInTheDocument()
    expect(within(view).getByText('$0.12 of $5.00')).toBeInTheDocument()
    const log = await within(view).findByRole('list', { name: 'Run log' })
    expect(within(log).getByText('Looking at the tests.')).toBeInTheDocument()
    expect(within(log).getByText('pytest -q')).toBeInTheDocument()
    expect(within(log).getByText(/Blocked by the policy: force pushes/)).toBeInTheDocument()
    expect(within(log).getByText(/Working without the github MCP server/)).toBeInTheDocument()
    expect(within(view).getByTitle('MCP servers')).toHaveTextContent('newrelic')

    const card = within(view).getByRole('article', { name: 'Approval: git push' })
    expect(within(card).getByText('git push origin wa/x')).toBeInTheDocument()
    await userEvent.type(within(card).getByLabelText('Note for the agent'), 'go ahead')
    await userEvent.click(within(card).getByRole('button', { name: 'Approve' }))

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/agents/runs/1/approvals/a1:answer',
        body: { approved: true, note: 'go ahead' },
      }),
    )
    await waitFor(() => expect(within(view).queryByRole('article')).not.toBeInTheDocument())
  })

  it('cancels a run, then deletes its worktree', async () => {
    runs = [run('1')]
    renderShell([featureModule], '/agents?run=1')

    await userEvent.click(await screen.findByRole('button', { name: 'Cancel run' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Delete worktree' }))

    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Delete worktree' })).not.toBeInTheDocument(),
    )
    expect(calls.map((c) => c.path)).toEqual(
      expect.arrayContaining(['/api/v1/agents/runs/1:cancel', '/api/v1/agents/runs/1:discard']),
    )
  })

  it('follow-up messages go to an active run', async () => {
    runs = [run('1')]
    renderShell([featureModule], '/agents?run=1')

    await userEvent.type(await screen.findByLabelText('Message to the agent'), 'Use pytest{Enter}')

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/agents/runs/1/messages',
        body: { text: 'Use pytest' },
      }),
    )
  })

  it('DSH-FR-02: the dashboard widget lists approvals and answers them in place', async () => {
    runs = [run('1', { status: 'waiting_approval', approvals: [PUSH] })]
    const Widget = featureModule.widgets?.[0]?.component
    if (!Widget) throw new Error('no widget')
    renderShell([{ ...featureModule, page: Widget }], '/agents')

    const card = await screen.findByRole('article', { name: 'Approval: git push' })
    expect(within(card).getByText(/Run 1: wants to git push/)).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Deny' }))

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          path: '/api/v1/agents/runs/1/approvals/a1:answer',
          body: { approved: false, note: null },
        }),
      ),
    )
  })

  it('the status bar counts approvals and approval requests notify me', async () => {
    const shown: { title: string; body?: string }[] = []
    class FakeNotification {
      onclick: (() => void) | null = null
      constructor(title: string, options?: { body?: string }) {
        shown.push({ title, body: options?.body })
      }
    }
    vi.stubGlobal('Notification', FakeNotification)
    runs = [run('1', { status: 'waiting_approval', approvals: [PUSH] })]
    renderShell([featureModule], '/agents')

    const status = await screen.findByRole('contentinfo', { name: 'Status' })
    expect(await within(status).findByText('Agents: 1 waiting for you')).toBeInTheDocument()

    act(() => {
      for (const listener of listeners) {
        listener({
          id: '9',
          type: 'Agents.ApprovalRequested',
          occurred_at: '2026-12-09T15:00:00Z',
          module: 'agents',
          aggregate_id: '1',
          data: {
            run_title: 'Fix the flaky test',
            action: 'git push',
            detail: 'git push origin wa/x',
          },
        })
      }
    })
    expect(shown).toEqual([
      { title: 'Agent wants to git push', body: 'Fix the flaky test\ngit push origin wa/x' },
    ])
  })
})

describe('describeTool', () => {
  it('shows the command, file or input', () => {
    expect(describeTool('Bash', { command: 'pytest' })).toBe('pytest')
    expect(describeTool('Edit', { file_path: 'a.py' })).toBe('a.py')
    expect(describeTool('mcp__github__get_pull_request', { number: 4 })).toBe('{"number":4}')
  })
})
