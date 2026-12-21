import { ChevronRight, Download, Plus } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { StatusDot, type Tone } from '@/shared/ui/StatusDot'

import { AppMcpCard } from './AppMcpCard'
import { AtlassianCard } from './AtlassianCard'
import { GitHubCard } from './GitHubCard'
import { IncidentSourcesGroup } from './IncidentSourcesGroup'
import { ImportPanel } from './ImportPanel'
import {
  type McpServer,
  useCheckMcpServer,
  useMcpServers,
  useRemoveMcpServer,
  useUpdateMcpServer,
} from './integrationsApi'
import { ServerForm } from './ServerForm'
import { SignIn } from './SignIn'

const STATUS: Record<McpServer['status'], { tone: Tone; label: string }> = {
  connected: { tone: 'ok', label: 'Connected' },
  failed: { tone: 'error', label: 'Not working' },
  needs_sign_in: { tone: 'warn', label: 'Sign in needed' },
  unknown: { tone: 'idle', label: 'Checking…' },
}

const SOURCE: Record<McpServer['source'], string | null> = {
  manual: null,
  claude_code_user: 'from Claude Code',
  claude_code_local: 'from Claude Code (project)',
  mcp_json: 'from .mcp.json',
}

function endpoint(s: McpServer): string {
  return s.url ?? [s.command, ...s.args].join(' ')
}

function ServerRow({ server, onEdit }: { server: McpServer; onEdit: () => void }) {
  const check = useCheckMcpServer()
  const update = useUpdateMcpServer()
  const remove = useRemoveMcpServer()
  const [showTools, setShowTools] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const status = server.enabled ? STATUS[server.status] : { tone: 'idle' as Tone, label: 'Off' }
  const source = SOURCE[server.source]
  const failure = check.error ?? update.error ?? remove.error

  return (
    <li aria-label={server.name} className="space-y-1.5 py-3">
      <div className="flex items-start gap-3">
        <div className={cn('min-w-0 flex-1 space-y-0.5', !server.enabled && 'opacity-60')}>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-0.5">
            <span className="font-mono text-[13px] font-medium">{server.name}</span>
            <span className="text-xs">
              <StatusDot tone={status.tone} label={status.label} />
            </span>
            {server.enabled && server.status === 'connected' && (
              <button
                type="button"
                aria-expanded={showTools}
                onClick={() => setShowTools(!showTools)}
                className="flex items-center gap-0.5 text-xs text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"
              >
                <ChevronRight
                  className={cn('size-3 transition-transform', showTools && 'rotate-90')}
                  aria-hidden
                />
                {server.tools.length === 1 ? '1 tool' : `${server.tools.length} tools`}
              </button>
            )}
            {source && <span className="text-xs text-zinc-400">{source}</span>}
          </p>
          <p className="truncate font-mono text-xs text-zinc-500" title={endpoint(server)}>
            {endpoint(server)}
          </p>
          {server.enabled && server.status === 'failed' && server.error && (
            <p className="text-xs text-red-600 dark:text-red-400">{server.error}</p>
          )}
          {server.enabled && server.oauth && <SignIn server={server} />}
          {server.token_source === 'gh' ? (
            <p className="text-xs text-zinc-500">Uses gh’s login · read-only</p>
          ) : (
            server.read_only && <p className="text-xs text-zinc-500">Read-only for agent runs</p>
          )}
        </div>
        <div className="flex flex-none flex-wrap justify-end gap-1">
          <Button
            className="h-7"
            disabled={check.isPending || !server.enabled}
            onClick={() => check.mutate(server.id)}
          >
            {check.isPending ? 'Checking…' : 'Check now'}
          </Button>
          <Button
            variant="ghost"
            className="h-7"
            disabled={update.isPending}
            onClick={() =>
              update.mutate({ id: server.id, version: server.version, enabled: !server.enabled })
            }
          >
            {server.enabled ? 'Turn off' : 'Turn on'}
          </Button>
          <Button variant="ghost" className="h-7" onClick={onEdit}>
            Edit
          </Button>
          {confirming ? (
            <>
              <Button
                variant="ghost"
                className="h-7 text-red-600 dark:text-red-400"
                disabled={remove.isPending}
                onClick={() => remove.mutate(server.id)}
              >
                Remove {server.name}
              </Button>
              <Button variant="ghost" className="h-7" onClick={() => setConfirming(false)}>
                Keep
              </Button>
            </>
          ) : (
            <Button variant="ghost" className="h-7" onClick={() => setConfirming(true)}>
              Remove
            </Button>
          )}
        </div>
      </div>
      {failure && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {failure.message}
        </p>
      )}
      {showTools && (
        <ul aria-label={`Tools of ${server.name}`} className="ml-1 space-y-0.5 border-l pl-3">
          {server.tools.map((t) => (
            <li key={t.name} className="text-xs">
              <span className="font-mono">{t.name}</span>
              {t.read_only && (
                <span className="text-emerald-700 dark:text-emerald-400"> · reads only</span>
              )}
              {t.description && <span className="text-zinc-500"> — {t.description}</span>}
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

type Panel = { kind: 'none' } | { kind: 'add' } | { kind: 'import' } | { kind: 'edit'; id: string }

/** Settings → Integrations: the MCP servers agents can use (specs/04 §6). */
export function IntegrationsSection() {
  const servers = useMcpServers()
  const [panel, setPanel] = useState<Panel>({ kind: 'none' })
  const close = () => setPanel({ kind: 'none' })
  const list = servers.data ?? []
  const editing = panel.kind === 'edit' ? list.find((s) => s.id === panel.id) : undefined

  return (
    <section aria-label="Integrations" className="space-y-2">
      <div className="flex items-center gap-2">
        <h2 className="flex-1 text-sm font-semibold">Integrations · MCP servers</h2>
        <Button className="h-7" onClick={() => setPanel({ kind: 'import' })}>
          <Download className="size-3.5" aria-hidden /> Import from Claude Code
        </Button>
        <Button className="h-7" onClick={() => setPanel({ kind: 'add' })}>
          <Plus className="size-3.5" aria-hidden /> Add server
        </Button>
      </div>

      <GitHubCard />
      <AtlassianCard />
      <AppMcpCard />
      <IncidentSourcesGroup />
      {panel.kind === 'import' && <ImportPanel onDone={close} />}
      {panel.kind === 'add' && <ServerForm onDone={close} />}
      {editing && <ServerForm key={editing.id} server={editing} onDone={close} />}

      <div className="rounded-lg border border-zinc-200 px-4 dark:border-zinc-800">
        {servers.isPending && <p className="py-3 text-zinc-500">Loading…</p>}
        {servers.isError && (
          <p role="alert" className="py-3 text-red-600 dark:text-red-400">
            {servers.error.message}
          </p>
        )}
        {servers.data && list.length === 0 && (
          <p className="py-3 text-zinc-500">
            No MCP servers yet. Import the ones you use in Claude Code, or add one.
          </p>
        )}
        {list.length > 0 && (
          <ul className="divide-y divide-zinc-100 dark:divide-zinc-900">
            {list.map((s) => (
              <ServerRow
                key={s.id}
                server={s}
                onEdit={() => setPanel({ kind: 'edit', id: s.id })}
              />
            ))}
          </ul>
        )}
      </div>
      <p className="text-xs text-zinc-500">
        Agent runs use the servers their profile asks for, plus any you pick when starting a run.
        Tools a server marks as read-only run without asking; others ask first.
      </p>
    </section>
  )
}
