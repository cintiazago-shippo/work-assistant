import { Check, Copy, Plug } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'

import { useAppMcpServer, useClaudeCodeCommands, useRegenerateAppMcpToken } from './integrationsApi'

type Copied = 'http' | 'stdio' | null

async function copy(text: string): Promise<void> {
  await navigator.clipboard?.writeText(text)
}

/** "Use Work Assistant from Claude Code" (S2.8, M2-D18): the app's own MCP server. The HTTP
 * command holds the token, so it is fetched only when copied and never shown in full. */
export function AppMcpCard() {
  const server = useAppMcpServer()
  const commands = useClaudeCodeCommands()
  const regenerate = useRegenerateAppMcpToken()
  const [copied, setCopied] = useState<Copied>(null)
  const [confirming, setConfirming] = useState(false)

  const done = (which: Copied) => {
    setCopied(which)
    window.setTimeout(() => setCopied(null), 2000)
  }
  const copyHttp = async () => {
    const result = await commands.mutateAsync()
    await copy(result.http)
    done('http')
  }
  const copyStdio = async () => {
    if (!server.data) return
    await copy(server.data.stdio_command)
    done('stdio')
  }
  const confirmRegenerate = async () => {
    const result = await regenerate.mutateAsync()
    setConfirming(false)
    await copy(result.http)
    done('http')
  }
  const error = server.error ?? commands.error ?? regenerate.error

  return (
    <section
      aria-label="Use Work Assistant from Claude Code"
      className="space-y-2 rounded-lg border border-zinc-200 px-4 py-3 dark:border-zinc-800"
    >
      <div className="flex items-center gap-3">
        <Plug className="size-4 text-zinc-500" aria-hidden />
        <p className="flex-1 font-medium">Use Work Assistant from Claude Code</p>
      </div>
      {server.isPending && <p className="text-xs text-zinc-500">Loading…</p>}
      {server.data && (
        <>
          <p className="text-xs text-zinc-500">
            Claude Code can add, list and complete your todos, read your goals and log activity (
            {server.data.tools.map((t) => t.name).join(', ')}). Run one of these commands once in a
            terminal; the app must be open when Claude Code uses it.
          </p>
          <div className="space-y-1">
            <p className="text-xs font-medium">Over HTTP (recommended)</p>
            <div className="flex items-center gap-2">
              <code className="min-w-0 flex-1 truncate rounded bg-zinc-100 px-2 py-1 text-xs dark:bg-zinc-900">
                claude mcp add --scope user --transport http work-assistant {server.data.url}{' '}
                --header "Authorization: Bearer ••••"
              </code>
              <Button
                className="h-7"
                aria-label="Copy the HTTP command"
                disabled={commands.isPending}
                onClick={() => void copyHttp()}
              >
                {copied === 'http' ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                {copied === 'http' ? 'Copied' : 'Copy'}
              </Button>
            </div>
          </div>
          <div className="space-y-1">
            <p className="text-xs font-medium">Over stdio</p>
            <div className="flex items-center gap-2">
              <code className="min-w-0 flex-1 truncate rounded bg-zinc-100 px-2 py-1 text-xs dark:bg-zinc-900">
                {server.data.stdio_command}
              </code>
              <Button
                className="h-7"
                aria-label="Copy the stdio command"
                onClick={() => void copyStdio()}
              >
                {copied === 'stdio' ? (
                  <Check className="size-3.5" />
                ) : (
                  <Copy className="size-3.5" />
                )}
                {copied === 'stdio' ? 'Copied' : 'Copy'}
              </Button>
            </div>
          </div>
          {confirming ? (
            <div role="group" aria-label="Regenerate token" className="flex items-center gap-2">
              <p className="flex-1 text-xs text-amber-700 dark:text-amber-400">
                The current token stops working at once: run the new HTTP command in Claude Code
                again.
              </p>
              <Button
                variant="primary"
                className="h-7"
                disabled={regenerate.isPending}
                onClick={() => void confirmRegenerate()}
              >
                {regenerate.isPending ? 'Regenerating…' : 'Regenerate and copy'}
              </Button>
              <Button className="h-7" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </div>
          ) : (
            <Button className="h-7" onClick={() => setConfirming(true)}>
              Regenerate token
            </Button>
          )}
        </>
      )}
      {error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {error.message}
        </p>
      )}
    </section>
  )
}
