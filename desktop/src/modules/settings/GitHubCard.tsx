import { GitPullRequest } from 'lucide-react'

import { Button } from '@/shared/ui/Button'
import { StatusDot } from '@/shared/ui/StatusDot'

import { useConnectGitHub, useGitHubStatus } from './integrationsApi'

/** GitHub through the gh CLI's login (M2-D2): who I am, and the read-only github MCP server
 * for runs (M2-D16). The token is read from gh when needed and never stored. */
export function GitHubCard() {
  const status = useGitHubStatus()
  const connect = useConnectGitHub()
  const data = status.data
  const server = data?.server
  const canConnect = data?.login && (!server || !server.enabled)

  return (
    <section
      aria-label="GitHub"
      className="space-y-1.5 rounded-lg border border-zinc-200 px-4 py-3 dark:border-zinc-800"
    >
      <div className="flex items-center gap-3">
        <GitPullRequest className="size-4 text-zinc-500" aria-hidden />
        <p className="flex-1 font-medium">GitHub</p>
        {canConnect && (
          <Button
            variant="primary"
            className="h-7"
            disabled={connect.isPending}
            onClick={() => connect.mutate()}
          >
            {connect.isPending ? 'Connecting…' : 'Connect GitHub'}
          </Button>
        )}
      </div>
      {status.isPending && <p className="text-xs text-zinc-500">Asking gh…</p>}
      {status.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {status.error.message}
        </p>
      )}
      {data && (
        <>
          <p className="text-xs">
            {data.login ? (
              <StatusDot
                tone="ok"
                label={`gh is logged in as ${data.login}${data.name ? ` (${data.name})` : ''}`}
              />
            ) : (
              <StatusDot tone="error" label={data.error ?? 'gh isn’t connected'} />
            )}
          </p>
          {server?.enabled ? (
            <p className="text-xs text-zinc-500">
              Agent runs can read pull requests, issues, code and checks through the{' '}
              <span className="font-mono">github</span> server below — read-only.
            </p>
          ) : (
            data.login && (
              <p className="text-xs text-zinc-500">
                Connect to let agent runs read GitHub (read-only) with gh’s login. The token stays
                with gh.
              </p>
            )
          )}
          {data.cli_path === null && (
            <p className="text-xs text-zinc-500">
              Install it with <code className="font-mono">brew install gh</code>, then run{' '}
              <code className="font-mono">gh auth login</code> and come back.
            </p>
          )}
        </>
      )}
      {connect.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {connect.error.message}
        </p>
      )}
    </section>
  )
}
