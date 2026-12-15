import { FolderGit2, Plug, Send } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'

import { ACTIVE, FINISHED, useRun, useRunAction, useSendMessage } from './api'
import { ApprovalCard } from './ApprovalCard'
import { usd } from './format'
import { RunLog } from './RunLog'
import { StatusBadge } from './StatusBadge'

function FollowUp({ runId }: { runId: string }) {
  const [text, setText] = useState('')
  const send = useSendMessage()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!text.trim()) return
    send.mutate({ runId, text: text.trim() }, { onSuccess: () => setText('') })
  }
  return (
    <form
      onSubmit={submit}
      className="flex gap-2 border-t border-zinc-200 pt-3 dark:border-zinc-800"
    >
      <input
        aria-label="Message to the agent"
        placeholder="Tell the agent something while it works…"
        value={text}
        onChange={(e) => setText(e.target.value)}
        className="h-8 flex-1 rounded-md border border-zinc-300 bg-transparent px-2 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700"
      />
      <Button type="submit" aria-label="Send" disabled={!text.trim() || send.isPending}>
        <Send className="size-3.5" aria-hidden />
      </Button>
    </form>
  )
}

/** One run: what it does, what waits for me, and its live log (specs/04 §4-5). */
export function RunView({ runId }: { runId: string }) {
  const run = useRun(runId)
  const action = useRunAction()

  if (run.isPending) return <p className="p-4 text-zinc-500">Loading…</p>
  if (run.isError)
    return (
      <p role="alert" className="p-4 text-red-600">
        {run.error.message}
      </p>
    )

  const r = run.data
  const pending = r.approvals.filter((a) => a.decision === null)
  const active = ACTIVE.includes(r.status)
  const finished = FINISHED.includes(r.status)
  const ws = r.workspace

  return (
    <section aria-label={r.title} className="flex h-full min-h-0 flex-col gap-3">
      <header className="space-y-1.5">
        <div className="flex items-start gap-2">
          <h2 className="min-w-0 flex-1 text-base font-semibold">{r.title}</h2>
          <StatusBadge status={r.status} />
        </div>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-zinc-500">
          <span>{r.profile}</span>
          <span>
            {usd(r.cost_usd)} of {usd(r.max_cost_usd)}
          </span>
          {r.turns > 0 && <span>{r.turns} turns</span>}
          {ws.extra_repos.length > 0 && (
            <span title={[ws.repo_path, ...ws.extra_repos.map((x) => x.path)].join('\n')}>
              reads {ws.extra_repos.length + 1} repos
            </span>
          )}
          {ws.branch && (
            <span className="flex items-center gap-1 font-mono">
              <FolderGit2 className="size-3" aria-hidden />
              {ws.branch}
            </span>
          )}
          {r.mcp_servers.length > 0 && (
            <span className="flex items-center gap-1" title="MCP servers">
              <Plug className="size-3" aria-hidden />
              {r.mcp_servers.join(', ')}
            </span>
          )}
        </p>
        {r.status_reason && !['running', 'waiting_approval'].includes(r.status) && (
          <p className="text-xs text-zinc-600 dark:text-zinc-400">{r.status_reason}</p>
        )}
        <div className="flex flex-wrap gap-2">
          {(active || r.status === 'queued' || r.status === 'paused') && (
            <Button className="h-7" onClick={() => action.mutate({ runId, action: 'cancel' })}>
              Cancel run
            </Button>
          )}
          {r.status === 'paused' && (
            <Button className="h-7" onClick={() => action.mutate({ runId, action: 'resume' })}>
              Resume
            </Button>
          )}
          {finished && ws.path && (
            <Button
              className="h-7"
              title={ws.path}
              onClick={() => action.mutate({ runId, action: 'discard' })}
            >
              Delete worktree
            </Button>
          )}
          {ws.path && (
            <span className="self-center truncate font-mono text-[11px] text-zinc-400">
              {ws.path}
            </span>
          )}
        </div>
        {action.error && (
          <p role="alert" className="text-xs text-red-600">
            {action.error.message}
          </p>
        )}
        {r.context_docs.length > 0 && (
          <details className="text-xs" open>
            <summary className="cursor-pointer text-zinc-700 select-none dark:text-zinc-300">
              Context · {r.context_docs.length} document{r.context_docs.length === 1 ? '' : 's'}
            </summary>
            <ul
              aria-label="Context documents"
              className="mt-1 space-y-0.5 font-mono text-[11px] text-zinc-500"
            >
              {r.context_docs.map((d) => (
                <li key={d.file_name} title={d.source ?? undefined}>
                  {d.file_name} · {d.kind} · {d.size.toLocaleString('en-US').replaceAll(',', ' ')}{' '}
                  {d.unit === 'bytes' ? 'bytes' : 'chars'}
                </li>
              ))}
            </ul>
          </details>
        )}
        {r.output && (
          <details className="text-xs">
            <summary className="cursor-pointer text-zinc-500 select-none">Output (JSON)</summary>
            <pre className="mt-1 max-h-60 overflow-auto rounded bg-zinc-50 p-2 font-mono text-[11px] dark:bg-zinc-900">
              {JSON.stringify(r.output, null, 2)}
            </pre>
          </details>
        )}
      </header>

      {pending.map((approval) => (
        <ApprovalCard key={approval.id} runId={runId} approval={approval} />
      ))}

      <div className="min-h-0 flex-1 overflow-y-auto pr-1">
        <RunLog runId={runId} />
      </div>

      {active && <FollowUp runId={runId} />}
    </section>
  )
}
