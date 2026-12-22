import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useConnection } from '@/shared/api/connection'
import type { WorkAssistantBridge } from '@/shared/bridge'
import { renderShell } from '@/test/render'

import { featureModule } from '.'
import type { ImportCandidate, McpServer } from './integrationsApi'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function server(name: string, extra: Partial<McpServer> = {}): McpServer {
  return {
    id: `id-${name}`,
    name,
    transport: 'stdio',
    command: 'npx',
    args: ['-y', `${name}-mcp`],
    cwd: null,
    url: null,
    env_names: [],
    header_names: [],
    oauth: false,
    oauth_client_id: null,
    oauth_scopes: null,
    token_source: null,
    read_only: false,
    source: 'manual',
    source_path: null,
    source_name: null,
    enabled: true,
    status: 'connected',
    checked_at: '2026-12-09T22:00:00Z',
    error: null,
    tools: [
      { name: 'get_issue', description: 'Get an issue', read_only: true },
      { name: 'create_issue', description: '', read_only: false },
    ],
    version: 1,
    created_at: '2026-12-09T22:00:00Z',
    updated_at: '2026-12-09T22:00:00Z',
    ...extra,
  }
}

function candidate(name: string, extra: Partial<ImportCandidate> = {}): ImportCandidate {
  return {
    key: `claude_code_user::${name}`,
    name,
    scope: 'user',
    path: null,
    original_name: name,
    transport: 'stdio',
    command: 'npx',
    args: [`${name}-mcp`],
    url: null,
    env_names: [],
    header_names: [],
    oauth: false,
    problems: [],
    existing_id: null,
    name_taken: false,
    ...extra,
  }
}

let servers: McpServer[] = []
let preview: ImportCandidate[] = []
let calls: {
  method: string
  path: string
  query: string
  body?: unknown
  ifMatch?: string | null
}[] = []
let github: Record<string, unknown> = {}
let atlassian: Record<string, unknown> = {}
let incidentServers: Record<string, McpServer | null> = {}

const INCIDENT_SOURCES = [
  { system: 'newrelic', label: 'New Relic', url: 'https://mcp.newrelic.com/mcp/', needs: false },
  { system: 'incidentio', label: 'incident.io', url: 'https://mcp.incident.io/mcp', needs: false },
  { system: 'slack', label: 'Slack', url: 'https://mcp.slack.com/mcp', needs: true },
] as const

function incidentSources() {
  return INCIDENT_SOURCES.map((s) => {
    const connected = incidentServers[s.system] ?? null
    return {
      system: s.system,
      label: s.label,
      url: s.url,
      note: `${s.label} note`,
      needs_client: s.needs,
      auth: s.system === 'incidentio' ? 'api_key' : 'oauth',
      tools:
        s.system === 'newrelic'
          ? [
              { name: 'get_entity', available: Boolean(connected) },
              { name: 'execute_nrql_query', available: false },
            ]
          : [],
      server: connected,
      redirect_uri: s.needs && connected ? 'http://127.0.0.1:53682/callback' : null,
    }
  })
}

beforeEach(() => {
  servers = []
  preview = []
  calls = []
  github = {
    cli_path: '/opt/homebrew/bin/gh',
    login: 'cintiazago-shippo',
    name: 'Cintia',
    error: null,
    server: null,
  }
  atlassian = { site_url: 'https://shippo.atlassian.net', server: null }
  incidentServers = {}
  useConnection.setState({ backend: { apiBaseUrl: 'http://127.0.0.1:1/api/v1', token: 't' } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const path = decodeURIComponent(url.pathname)
    const body = ['POST', 'PATCH'].includes(request.method)
      ? await request.json().catch(() => undefined)
      : undefined
    calls.push({
      method: request.method,
      path,
      query: url.search,
      body,
      ...(request.method === 'PATCH' ? { ifMatch: request.headers.get('if-match') } : {}),
    })
    const base = '/api/v1/integrations/mcp-servers'
    if (path === '/api/v1/agents/claude') {
      return json({
        connected: true,
        source: 'keychain',
        kind: 'oauth_token',
        cli_path: '/c',
        cli_version: '2',
      })
    }
    if (path === '/api/v1/mcp_server') {
      return json({
        url: 'http://127.0.0.1:58765/api/v1/mcp_server/mcp',
        tools: [
          { name: 'todos_add', title: 'Add a todo', read_only: false },
          { name: 'todos_list', title: 'List todos', read_only: true },
        ],
        stdio_command: "claude mcp add --scope user work-assistant -- '/Apps/wa' mcp",
      })
    }
    if (path === '/api/v1/mcp_server:claude-code-commands') {
      return json({ http: 'claude mcp add … Bearer tok-1', stdio: 'stdio-command' })
    }
    if (path === '/api/v1/mcp_server/token:regenerate') {
      return json({ http: 'claude mcp add … Bearer tok-2', stdio: 'stdio-command' })
    }
    if (path === '/api/v1/integrations/incident-sources') return json(incidentSources())
    const source = /^\/api\/v1\/integrations\/incident-sources\/(\w+):connect$/.exec(path)
    if (source?.[1]) {
      const b = body as { client_id: string | null; api_key: string | null }
      const keyed = source[1] === 'incidentio'
      const added = server(keyed ? 'incident-io' : source[1], {
        transport: 'http',
        command: null,
        args: [],
        url: INCIDENT_SOURCES.find((s) => s.system === source[1])?.url ?? null,
        oauth: !keyed,
        oauth_client_id: b.client_id,
        header_names: keyed ? ['Authorization'] : [],
        read_only: true,
        status: keyed ? 'connected' : 'needs_sign_in',
        tools: [],
      })
      servers.push(added)
      incidentServers[source[1]] = added
      return json(incidentSources().find((s) => s.system === source[1]))
    }
    if (path === '/api/v1/integrations/atlassian') return json(atlassian)
    if (path === '/api/v1/integrations/atlassian:connect') {
      const added = server('atlassian', {
        transport: 'http',
        command: null,
        args: [],
        url: 'https://mcp.atlassian.com/v2/mcp',
        oauth: true,
        read_only: true,
        status: 'needs_sign_in',
        error: 'the server asks to sign in',
        tools: [],
      })
      servers.push(added)
      atlassian = { ...atlassian, server: added }
      return json(atlassian)
    }
    if (path === '/api/v1/integrations/github') return json(github)
    if (path === '/api/v1/integrations/github:connect') {
      const added = server('github', {
        transport: 'http',
        command: null,
        args: [],
        url: 'https://api.githubcopilot.com/mcp/readonly',
        token_source: 'gh',
      })
      servers.push(added)
      github = { ...github, server: added }
      return json(github)
    }
    if (path === base && request.method === 'GET') return json(servers)
    if (path === base && request.method === 'POST') {
      const added = server((body as { name: string }).name, { status: 'unknown', tools: [] })
      servers.push(added)
      return json(added, 201)
    }
    if (path === `${base}/import-preview`) {
      if (url.searchParams.get('repo') === '/no-mcp-json') {
        return json(
          {
            status: 422,
            code: 'INVALID_VALUE',
            title: 'Invalid',
            type: 'x',
            detail: 'there is no .mcp.json in /no-mcp-json',
          },
          422,
        )
      }
      return json(preview)
    }
    if (path === `${base}:import`) {
      const items = (body as { items: { key: string; name: string }[] }).items
      const imported = items.map((i) =>
        server(i.name, { source: 'claude_code_user', status: 'unknown' }),
      )
      servers.push(...imported)
      return json(imported)
    }
    const one = /mcp-servers\/([^/:]+)(:[a-z-]+)?$/.exec(path)
    if (one) {
      const item = servers.find((s) => s.id === one[1])
      if (!item) return json({ status: 404, code: 'NOT_FOUND', title: 'x', type: 'x' }, 404)
      if (one[2] === ':check') return json(Object.assign(item, { status: 'connected' }))
      if (one[2] === ':sign-in')
        return json({ authorization_url: 'https://login.example.com/authorize?x=1' })
      if (one[2] === ':cancel-sign-in') return new Response(null, { status: 204 })
      if (one[2] === ':sign-out') {
        return json(
          Object.assign(item, { status: 'needs_sign_in', oauth_scopes: null, checked_at: 'later' }),
        )
      }
      if (request.method === 'DELETE') {
        servers = servers.filter((s) => s !== item)
        return new Response(null, { status: 204 })
      }
      return json(Object.assign(item, body as object, { version: item.version + 1 }))
    }
    return json({ status: 'ok', version: '0.1.0', database: 'ok' })
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  useConnection.setState({ backend: null })
  delete window.workAssistant
})

async function section() {
  renderShell([featureModule], '/settings')
  return screen.findByRole('region', { name: 'Integrations' })
}

describe('Settings → Integrations (specs/04 §6)', () => {
  it('lists servers with their status, tools and errors', async () => {
    servers = [
      server('linear', { source: 'claude_code_user' }),
      server('sentry', { status: 'failed', error: "couldn't start npx: not found" }),
      server('newrelic', {
        transport: 'http',
        command: null,
        args: [],
        url: 'https://mcp.newrelic.com/mcp/',
        status: 'needs_sign_in',
        tools: [],
      }),
    ]
    const integrations = await section()

    const linear = await within(integrations).findByRole('listitem', { name: 'linear' })
    expect(within(linear).getByText('Connected')).toBeInTheDocument()
    expect(within(linear).getByText('from Claude Code')).toBeInTheDocument()
    await userEvent.click(within(linear).getByRole('button', { name: /2 tools/ }))
    const tools = within(linear).getByRole('list', { name: 'Tools of linear' })
    expect(within(tools).getByText(/reads only/)).toBeInTheDocument()

    const sentry = within(integrations).getByRole('listitem', { name: 'sentry' })
    expect(within(sentry).getByText("couldn't start npx: not found")).toBeInTheDocument()
    const newrelic = within(integrations).getByRole('listitem', { name: 'newrelic' })
    expect(within(newrelic).getByText('Sign in needed')).toBeInTheDocument()
  })

  it('adds a local server with a secret (sent once, then only its name)', async () => {
    const integrations = await section()
    await userEvent.click(within(integrations).getByRole('button', { name: /Add server/ }))
    const form = screen.getByRole('form', { name: 'Add MCP server' })
    await userEvent.type(within(form).getByRole('textbox', { name: 'Name' }), 'linear')
    await userEvent.type(within(form).getByRole('textbox', { name: 'Command' }), 'npx')
    await userEvent.type(
      within(form).getByRole('textbox', { name: 'Arguments' }),
      '-y linear-mcp --label "my team"',
    )
    await userEvent.click(within(form).getByRole('button', { name: 'Add' }))
    await userEvent.type(
      within(form).getByLabelText('Environment variables: name'),
      'LINEAR_API_KEY',
    )
    await userEvent.type(
      within(form).getByLabelText('Environment variables: value of LINEAR_API_KEY'),
      'lin_secret',
    )
    await userEvent.click(within(form).getByRole('button', { name: 'Add server' }))

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/integrations/mcp-servers',
        query: '',
        body: {
          name: 'linear',
          transport: 'stdio',
          command: 'npx',
          args: ['-y', 'linear-mcp', '--label', 'my team'],
          url: null,
          env: [{ name: 'LINEAR_API_KEY', value: 'lin_secret' }],
          headers: [],
          oauth: false,
          read_only: false,
        },
      }),
    )
    expect(
      await within(integrations).findByRole('listitem', { name: 'linear' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add MCP server' })).not.toBeInTheDocument()
  })

  it('editing keeps saved secrets unless retyped', async () => {
    servers = [server('linear', { env_names: ['LINEAR_API_KEY'] })]
    const integrations = await section()
    const row = await within(integrations).findByRole('listitem', { name: 'linear' })
    await userEvent.click(within(row).getByRole('button', { name: 'Edit' }))
    const form = screen.getByRole('form', { name: 'Edit linear' })
    expect(
      within(form).getByLabelText('Environment variables: value of LINEAR_API_KEY'),
    ).toHaveAttribute('placeholder', expect.stringMatching(/saved/))
    await userEvent.click(within(form).getByRole('button', { name: 'Save' }))

    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PATCH')).toMatchObject({
        ifMatch: '1',
        body: { env: [{ name: 'LINEAR_API_KEY', value: null }] },
      }),
    )
  })

  it('checks, turns off and removes a server', async () => {
    servers = [server('linear', { status: 'failed', error: 'boom' })]
    const integrations = await section()
    const row = await within(integrations).findByRole('listitem', { name: 'linear' })

    await userEvent.click(within(row).getByRole('button', { name: 'Check now' }))
    expect(await within(row).findByText('Connected')).toBeInTheDocument()

    await userEvent.click(within(row).getByRole('button', { name: 'Turn off' }))
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PATCH')).toMatchObject({
        ifMatch: '1',
        body: { enabled: false },
      }),
    )
    expect(await within(row).findByText('Off')).toBeInTheDocument()

    await userEvent.click(within(row).getByRole('button', { name: 'Remove' }))
    await userEvent.click(within(row).getByRole('button', { name: 'Remove linear' }))
    await waitFor(() =>
      expect(
        within(integrations).queryByRole('listitem', { name: 'linear' }),
      ).not.toBeInTheDocument(),
    )
  })

  it('M2-D12: imports chosen servers from Claude Code', async () => {
    window.workAssistant = {
      platform: 'darwin',
      chooseFolder: async () => '/no-mcp-json',
    } as unknown as WorkAssistantBridge
    servers = [server('github')]
    preview = [
      candidate('linear', { env_names: ['LINEAR_API_KEY'] }),
      candidate('github', { name_taken: true }),
      candidate('db', {
        scope: 'local',
        path: '/Users/cintia/dev/projects/api',
        problems: ["it needs $DB_URL, which isn't set"],
      }),
    ]
    const integrations = await section()
    await userEvent.click(
      within(integrations).getByRole('button', { name: /Import from Claude Code/ }),
    )
    const panel = await screen.findByRole('region', { name: 'Import from Claude Code' })

    expect(await within(panel).findByText('To the Keychain: LINEAR_API_KEY')).toBeInTheDocument()
    expect(within(panel).getByText('Project ~/dev/projects/api')).toBeInTheDocument()
    expect(within(panel).getByText(/Can’t import: it needs \$DB_URL/)).toBeInTheDocument()
    expect(within(panel).getByRole('checkbox', { name: 'Import db' })).toBeDisabled()
    expect(within(panel).getByRole('checkbox', { name: 'Import linear' })).toBeChecked()
    expect(within(panel).getByRole('button', { name: 'Import 1 server' })).toBeEnabled()
    expect(within(panel).getByText(/Another server is called github/)).toBeInTheDocument()

    // Rename the clashing one and pick it too.
    const name = within(panel).getByRole('textbox', { name: 'Name for github' })
    await userEvent.clear(name)
    await userEvent.type(name, 'github-cc')
    await userEvent.click(within(panel).getByRole('checkbox', { name: 'Import github' }))

    // A folder without .mcp.json shows the backend's message.
    await userEvent.click(within(panel).getByRole('button', { name: /Add a repo’s .mcp.json/ }))
    expect(await within(panel).findByRole('alert')).toHaveTextContent('no .mcp.json')

    await userEvent.click(within(panel).getByRole('button', { name: 'Import 2 servers' }))
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith(':import'))?.body).toEqual({
        items: [
          { key: 'claude_code_user::linear', name: 'linear' },
          { key: 'claude_code_user::github', name: 'github-cc' },
        ],
        repo: null,
      }),
    )
  })

  it('M2-D11: signs in through the browser and comes back connected', async () => {
    const opened: string[] = []
    window.workAssistant = {
      platform: 'darwin',
      openExternal: async (url: string) => {
        opened.push(url)
      },
    } as unknown as WorkAssistantBridge
    servers = [
      server('newrelic', {
        transport: 'http',
        command: null,
        args: [],
        url: 'https://mcp.newrelic.com/mcp/',
        oauth: true,
        status: 'needs_sign_in',
        error: 'the server asks to sign in',
        tools: [],
      }),
    ]
    const integrations = await section()
    const row = await within(integrations).findByRole('listitem', { name: 'newrelic' })
    expect(within(row).getByText(/This server asks you to sign in/)).toBeInTheDocument()

    await userEvent.click(within(row).getByRole('button', { name: 'Sign in' }))
    expect(await within(row).findByRole('status')).toHaveTextContent('Waiting for the browser')
    expect(opened).toEqual(['https://login.example.com/authorize?x=1'])

    await userEvent.click(within(row).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(calls.some((c) => c.path.endsWith(':cancel-sign-in'))).toBe(true))
  })

  it('shows the granted read-only scopes and signs out', async () => {
    servers = [
      server('newrelic', {
        transport: 'http',
        command: null,
        args: [],
        url: 'https://mcp.newrelic.com/mcp/',
        oauth: true,
        oauth_scopes: 'observability:read offline_access',
      }),
    ]
    const integrations = await section()
    const row = await within(integrations).findByRole('listitem', { name: 'newrelic' })
    expect(within(row).getByTitle('Permissions granted')).toHaveTextContent('observability:read')

    await userEvent.click(within(row).getByRole('button', { name: 'Sign out' }))
    expect(await within(row).findByText('Sign in needed')).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('says why a sign-in did not finish', async () => {
    servers = [
      server('newrelic', {
        transport: 'http',
        command: null,
        args: [],
        url: 'https://mcp.newrelic.com/mcp/',
        oauth: true,
        status: 'needs_sign_in',
        error: 'sign-in cancelled',
        tools: [],
      }),
    ]
    const integrations = await section()
    expect(
      await within(integrations).findByText('Sign-in didn’t finish: sign-in cancelled.'),
    ).toBeInTheDocument()
  })

  it('S2.6: connects GitHub with gh’s login, read-only', async () => {
    const integrations = await section()
    const card = within(integrations).getByRole('region', { name: 'GitHub' })
    expect(
      await within(card).findByText(/gh is logged in as cintiazago-shippo/),
    ).toBeInTheDocument()

    await userEvent.click(within(card).getByRole('button', { name: 'Connect GitHub' }))
    expect(await within(card).findByText(/read-only/)).toBeInTheDocument()
    expect(within(card).queryByRole('button', { name: 'Connect GitHub' })).not.toBeInTheDocument()
    const row = await within(integrations).findByRole('listitem', { name: 'github' })
    expect(within(row).getByText('Uses gh’s login · read-only')).toBeInTheDocument()
  })

  it('says how to set up gh when it is missing or logged out', async () => {
    github = {
      cli_path: null,
      login: null,
      name: null,
      error: "the GitHub CLI (gh) isn't installed: run `brew install gh`, then `gh auth login`",
      server: null,
    }
    const integrations = await section()
    const card = within(integrations).getByRole('region', { name: 'GitHub' })
    expect(await within(card).findByText(/isn't installed/)).toBeInTheDocument()
    expect(within(card).getByText('brew install gh')).toBeInTheDocument()
    expect(within(card).queryByRole('button', { name: 'Connect GitHub' })).not.toBeInTheDocument()
  })

  it('S2.7: connects Atlassian read-only, then asks to sign in', async () => {
    const integrations = await section()
    const card = within(integrations).getByRole('region', { name: 'Atlassian' })
    expect(await within(card).findByText(/shippo\.atlassian\.net/)).toBeInTheDocument()

    await userEvent.click(within(card).getByRole('button', { name: 'Connect Atlassian' }))
    expect(await within(card).findByText(/Sign in needed/)).toBeInTheDocument()
    expect(within(card).getByText(/read-only: creating, editing/)).toBeInTheDocument()
    const row = await within(integrations).findByRole('listitem', { name: 'atlassian' })
    expect(within(row).getByText('Read-only for agent runs')).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('S6.2: connects New Relic and Slack as incident sources, read-only', async () => {
    const user = userEvent.setup()
    const integrations = await section()
    const group = await within(integrations).findByRole('region', { name: 'Incident sources' })
    const newRelic = await within(group).findByRole('region', { name: 'New Relic' })
    expect(newRelic).toHaveTextContent('get_entity')
    await user.click(within(newRelic).getByRole('button', { name: 'Connect New Relic' }))
    expect(await within(newRelic).findByText(/Sign in needed/)).toBeInTheDocument()
    expect(within(newRelic).getAllByLabelText('listed')).toHaveLength(1)
    const row = await within(integrations).findByRole('listitem', { name: 'newrelic' })
    expect(within(row).getByRole('button', { name: 'Sign in' })).toBeInTheDocument()

    const slack = within(group).getByRole('region', { name: 'Slack' })
    const connectSlack = within(slack).getByRole('button', { name: 'Connect Slack' })
    expect(connectSlack).toBeDisabled() // needs the app's client ID and secret
    await user.type(within(slack).getByLabelText('Client ID'), '123.456')
    await user.type(within(slack).getByLabelText('Client secret'), 'shh')
    await user.click(connectSlack)
    expect(await within(slack).findByText('http://127.0.0.1:53682/callback')).toBeInTheDocument()
    expect(
      calls.find((c) => c.path === '/api/v1/integrations/incident-sources/slack:connect')?.body,
    ).toEqual({ client_id: '123.456', client_secret: 'shh', api_key: null })
  })

  it('S6.2b: incident.io connects with an API key, and the key can be changed', async () => {
    const user = userEvent.setup()
    const integrations = await section()
    const group = await within(integrations).findByRole('region', { name: 'Incident sources' })
    const card = await within(group).findByRole('region', { name: 'incident.io' })
    const connectButton = within(card).getByRole('button', { name: 'Connect incident.io' })
    expect(connectButton).toBeDisabled() // needs a key
    await user.type(within(card).getByLabelText('API key'), ' inc_key ')
    await user.click(connectButton)
    expect(await within(card).findByText('Connected')).toBeInTheDocument()
    expect(within(card).queryByLabelText('API key')).toBeNull()
    expect(
      calls.find((c) => c.path === '/api/v1/integrations/incident-sources/incidentio:connect')
        ?.body,
    ).toEqual({ client_id: null, client_secret: null, api_key: 'inc_key' })

    await user.click(within(card).getByRole('button', { name: 'Change key' }))
    const save = within(card).getByRole('button', { name: 'Save key' })
    expect(save).toBeDisabled()
    await user.type(within(card).getByLabelText('API key'), 'inc_key2')
    await user.click(save)
    await waitFor(() => expect(within(card).queryByLabelText('API key')).toBeNull())
    expect(calls.filter((c) => c.path.endsWith('incidentio:connect')).at(-1)?.body).toMatchObject({
      api_key: 'inc_key2',
    })
  })

  it('S2.8: copies the Claude Code commands and regenerates the token after confirming', async () => {
    const writeText = vi.fn(async () => {})
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const integrations = await section()
    const card = within(integrations).getByRole('region', {
      name: 'Use Work Assistant from Claude Code',
    })
    expect(await within(card).findByText(/todos_add, todos_list/)).toBeInTheDocument()
    expect(within(card).getByText(/Bearer ••••/)).toBeInTheDocument()
    expect(within(card).queryByText(/tok-1/)).not.toBeInTheDocument()

    await userEvent.click(within(card).getByRole('button', { name: 'Copy the HTTP command' }))
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith('claude mcp add … Bearer tok-1'))
    await userEvent.click(within(card).getByRole('button', { name: 'Copy the stdio command' }))
    await waitFor(() =>
      expect(writeText).toHaveBeenLastCalledWith(
        "claude mcp add --scope user work-assistant -- '/Apps/wa' mcp",
      ),
    )

    await userEvent.click(within(card).getByRole('button', { name: 'Regenerate token' }))
    expect(calls.some((c) => c.path.endsWith('token:regenerate'))).toBe(false)
    const confirm = within(card).getByRole('group', { name: 'Regenerate token' })
    expect(within(confirm).getByText(/stops working at once/)).toBeInTheDocument()
    await userEvent.click(within(confirm).getByRole('button', { name: 'Regenerate and copy' }))
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith('claude mcp add … Bearer tok-2'))
  })

  it('M2-D17: a remote server can be made read-only', async () => {
    const integrations = await section()
    await userEvent.click(within(integrations).getByRole('button', { name: /Add server/ }))
    const form = screen.getByRole('form', { name: 'Add MCP server' })
    await userEvent.type(within(form).getByRole('textbox', { name: 'Name' }), 'docs')
    await userEvent.selectOptions(within(form).getByRole('combobox', { name: 'Kind' }), 'http')
    await userEvent.type(
      within(form).getByRole('textbox', { name: 'URL' }),
      'https://docs.example.com/mcp',
    )
    await userEvent.click(within(form).getByRole('checkbox', { name: /Read-only for agent runs/ }))
    await userEvent.click(within(form).getByRole('button', { name: 'Add server' }))
    await waitFor(() =>
      expect(
        calls.find((c) => c.method === 'POST' && c.path.endsWith('/mcp-servers'))?.body,
      ).toMatchObject({ transport: 'http', read_only: true }),
    )
  })
})
