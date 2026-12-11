import { Ticket } from 'lucide-react'

import { Button } from '@/shared/ui/Button'
import { StatusDot, type Tone } from '@/shared/ui/StatusDot'

import { useAtlassianStatus, useConnectAtlassian } from './integrationsApi'

const SERVER_STATUS: Record<string, { tone: Tone; label: string }> = {
  connected: { tone: 'ok', label: 'Connected' },
  needs_sign_in: {
    tone: 'warn',
    label: 'Sign in needed — use Sign in on the atlassian server below',
  },
  failed: { tone: 'error', label: 'Not working — see the atlassian server below' },
  unknown: { tone: 'idle', label: 'Checking…' },
}

/** Atlassian (S2.7): Jira and Confluence through Atlassian's MCP server, signed in by the
 * app (M2-D11) and read-only for agent runs (M2-D17). */
export function AtlassianCard() {
  const status = useAtlassianStatus()
  const connect = useConnectAtlassian()
  const server = status.data?.server
  const site = status.data?.site_url?.replace(/^https?:\/\//, '')
  const state = server?.enabled ? SERVER_STATUS[server.status] : undefined

  return (
    <section
      aria-label="Atlassian"
      className="space-y-1.5 rounded-lg border border-zinc-200 px-4 py-3 dark:border-zinc-800"
    >
      <div className="flex items-center gap-3">
        <Ticket className="size-4 text-zinc-500" aria-hidden />
        <p className="flex-1 font-medium">
          Atlassian{site && <span className="font-normal text-zinc-500"> · {site}</span>}
        </p>
        {status.data && !server?.enabled && (
          <Button
            variant="primary"
            className="h-7"
            disabled={connect.isPending}
            onClick={() => connect.mutate()}
          >
            {connect.isPending ? 'Connecting…' : 'Connect Atlassian'}
          </Button>
        )}
      </div>
      {status.isPending && <p className="text-xs text-zinc-500">Loading…</p>}
      {status.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {status.error.message}
        </p>
      )}
      {state ? (
        <>
          <p className="text-xs">
            <StatusDot tone={state.tone} label={state.label} />
          </p>
          <p className="text-xs text-zinc-500">
            Agent runs can read Jira and Confluence through the{' '}
            <span className="font-mono">atlassian</span> server — read-only: creating, editing,
            commenting and transitions are refused.
          </p>
        </>
      ) : (
        status.data && (
          <p className="text-xs text-zinc-500">
            Connect, then sign in with your Atlassian account in the browser. The app keeps the
            token in your Keychain; agent runs only read.
          </p>
        )
      )}
      {connect.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {connect.error.message}
        </p>
      )}
    </section>
  )
}
