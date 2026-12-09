import { CheckCircle2, Copy, XCircle } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import {
  type ClaudeStatus,
  useClaudeStatus,
  useRemoveClaudeToken,
  useSaveClaudeToken,
  useTestClaude,
} from './api'

const SETUP_COMMAND = 'claude setup-token'

function describe(status: ClaudeStatus): string {
  if (!status.connected) return 'Not connected'
  const how = status.kind === 'api_key' ? 'an API key' : 'your Claude Code login'
  const where = status.source === 'environment' ? 'from the environment' : 'saved in the Keychain'
  return `Connected with ${how}, ${where}`
}

function TokenForm({ onSaved }: { onSaved?: () => void }) {
  const [token, setToken] = useState('')
  const save = useSaveClaudeToken()

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!token.trim()) return
    save.mutate(token.trim(), {
      onSuccess: () => {
        setToken('')
        onSaved?.()
      },
    })
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <ol className="list-decimal space-y-2 pl-5 text-[13px] text-zinc-600 dark:text-zinc-400">
        <li>
          In Terminal, run{' '}
          <code className="rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-xs dark:bg-zinc-800">
            {SETUP_COMMAND}
          </code>{' '}
          <Button
            variant="ghost"
            className="h-6 px-1.5"
            aria-label="Copy the command"
            onClick={() => void navigator.clipboard?.writeText(SETUP_COMMAND)}
          >
            <Copy className="size-3.5" aria-hidden />
          </Button>
          <br />
          It opens your browser to sign in with your Shippo Claude account and prints a token that
          lasts a year.
        </li>
        <li>Paste the token here. It is stored in your macOS Keychain.</li>
      </ol>
      <div className="flex gap-2">
        <input
          type="password"
          aria-label="Claude token"
          placeholder="sk-ant-oat01-…"
          autoComplete="off"
          value={token}
          onChange={(e) => {
            setToken(e.target.value)
            save.reset()
          }}
          className="h-8 flex-1 rounded-md border border-zinc-300 bg-transparent px-2 font-mono text-xs outline-none focus:border-indigo-500 dark:border-zinc-700"
        />
        <Button type="submit" variant="primary" disabled={!token.trim() || save.isPending}>
          Save
        </Button>
      </div>
      {save.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {save.error.message}
        </p>
      )}
    </form>
  )
}

/** Settings → Claude: how agents reach Claude (M2-D1). */
export function ClaudeSection() {
  const status = useClaudeStatus()
  const test = useTestClaude()
  const remove = useRemoveClaudeToken()
  const [replacing, setReplacing] = useState(false)

  return (
    <section aria-label="Claude" className="space-y-2">
      <h2 className="text-sm font-semibold">Claude</h2>
      <div className="space-y-4 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
        {status.isPending && <p className="text-zinc-500">Checking…</p>}
        {status.isError && (
          <p role="alert" className="text-red-600 dark:text-red-400">
            {status.error.message}
          </p>
        )}
        {status.data && (
          <>
            <div className="space-y-1">
              <p className="flex items-center gap-2 font-medium">
                {status.data.connected ? (
                  <CheckCircle2 className="size-4 text-emerald-600" aria-hidden />
                ) : (
                  <XCircle className="size-4 text-zinc-400" aria-hidden />
                )}
                {describe(status.data)}
              </p>
              <p
                className={cn(
                  'text-xs',
                  status.data.cli_path ? 'text-zinc-500' : 'text-amber-700 dark:text-amber-400',
                )}
              >
                {status.data.cli_path
                  ? `Agents run ${status.data.cli_version ?? 'Claude Code'} (${status.data.cli_path})`
                  : 'Claude Code is not installed on this Mac: agents need it (claude.com/code).'}
              </p>
            </div>

            {(!status.data.connected || replacing) && (
              <TokenForm onSaved={() => setReplacing(false)} />
            )}

            {status.data.connected && (
              <div className="flex flex-wrap items-center gap-2">
                <Button disabled={test.isPending} onClick={() => test.mutate()}>
                  {test.isPending ? 'Testing…' : 'Test connection'}
                </Button>
                {status.data.source === 'keychain' && !replacing && (
                  <>
                    <Button onClick={() => setReplacing(true)}>Replace token</Button>
                    <Button
                      variant="ghost"
                      disabled={remove.isPending}
                      onClick={() => remove.mutate()}
                    >
                      Remove
                    </Button>
                  </>
                )}
              </div>
            )}
            {test.data && (
              <p
                role="status"
                className={cn(
                  'text-[13px]',
                  test.data.ok ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-600',
                )}
              >
                {test.data.ok
                  ? `${test.data.message} (${test.data.model ?? 'model'})`
                  : test.data.message}
              </p>
            )}
          </>
        )}
      </div>
    </section>
  )
}
