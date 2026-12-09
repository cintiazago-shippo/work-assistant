import {
  AlertCircle,
  AlertTriangle,
  Brain,
  CheckCircle2,
  ChevronRight,
  Terminal,
  User,
} from 'lucide-react'
import { useEffect, useRef } from 'react'

import { cn } from '@/shared/ui/cn'

import { type RunLine, useRunLog } from './api'

type Payload = Record<string, unknown>

const str = (value: unknown): string =>
  typeof value === 'string'
    ? value
    : value === undefined || value === null
      ? ''
      : JSON.stringify(value)

/** One-line summary of a tool call: the command, the file, or the input. */
export function describeTool(tool: string, input: unknown): string {
  const data = (input ?? {}) as Payload
  if (typeof data['command'] === 'string') return data['command']
  if (typeof data['file_path'] === 'string') return data['file_path']
  if (typeof data['pattern'] === 'string') return data['pattern']
  if (typeof data['url'] === 'string') return data['url']
  const text = str(input)
  return text === '{}' ? tool : text
}

function Details({
  summary,
  children,
  tone,
}: {
  summary: React.ReactNode
  children: string
  tone?: string
}) {
  return (
    <details className="group">
      <summary className={cn('flex cursor-pointer list-none items-center gap-1.5', tone)}>
        <ChevronRight
          className="size-3 shrink-0 transition-transform group-open:rotate-90"
          aria-hidden
        />
        {summary}
      </summary>
      <pre className="mt-1 ml-4.5 max-h-72 overflow-auto rounded bg-zinc-50 px-2 py-1.5 font-mono text-xs whitespace-pre-wrap dark:bg-zinc-900">
        {children}
      </pre>
    </details>
  )
}

function Line({ line }: { line: RunLine }) {
  const p = line.payload as Payload
  switch (line.kind) {
    case 'message':
      return <p className="whitespace-pre-wrap">{str(p['text'])}</p>
    case 'thinking_summary':
      return (
        <Details
          summary={
            <span className="flex items-center gap-1 italic">
              <Brain className="size-3" aria-hidden />
              Thinking
            </span>
          }
          tone="text-zinc-500"
        >
          {str(p['text'])}
        </Details>
      )
    case 'tool_call':
      return (
        <Details
          summary={
            <span className="flex min-w-0 items-center gap-1.5 font-mono text-xs">
              <Terminal className="size-3 shrink-0 text-zinc-400" aria-hidden />
              <span className="text-zinc-500">{str(p['tool'])}</span>
              <span className="truncate">{describeTool(str(p['tool']), p['input'])}</span>
            </span>
          }
        >
          {JSON.stringify(p['input'], null, 2)}
        </Details>
      )
    case 'tool_result':
      return p['error'] !== undefined ? (
        <Details
          summary={<span className="text-xs">Not done: {str(p['error']).slice(0, 120)}</span>}
          tone="text-red-600 dark:text-red-400"
        >
          {str(p['error'])}
        </Details>
      ) : (
        <Details summary={<span className="text-xs text-zinc-500">Result</span>}>
          {str(p['output']) || '(no output)'}
        </Details>
      )
    case 'approval_requested':
      return (
        <p className="text-xs text-amber-700 dark:text-amber-400">
          Asked you: {str(p['action'])} — {str(p['detail'])}
        </p>
      )
    case 'approval_resolved':
      return (
        <p
          className={cn(
            'text-xs',
            p['decision'] === 'approved'
              ? 'text-emerald-700 dark:text-emerald-400'
              : 'text-red-600 dark:text-red-400',
          )}
        >
          {p['by'] === 'policy'
            ? `Blocked by the policy: ${str(p['reason'])}`
            : `You ${str(p['decision'])}${p['note'] ? `: “${str(p['note'])}”` : ''}`}
        </p>
      )
    case 'user_message':
      return (
        <p className="ml-auto flex max-w-[80%] items-start gap-1.5 rounded-lg bg-indigo-50 px-3 py-1.5 dark:bg-indigo-950/40">
          <User className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          <span className="whitespace-pre-wrap">{str(p['text'])}</span>
        </p>
      )
    case 'outcome':
      return (
        <div className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50/60 px-3 py-2 dark:border-emerald-900/60 dark:bg-emerald-950/20">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-hidden />
          <p className="whitespace-pre-wrap">{str(p['summary'])}</p>
        </div>
      )
    case 'error':
      return (
        <p className="flex items-start gap-1.5 text-red-600 dark:text-red-400">
          <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
          {str(p['message'])}
        </p>
      )
    case 'warning':
      return (
        <p className="flex items-start gap-1.5 text-amber-700 dark:text-amber-400">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
          {str(p['message'])}
        </p>
      )
    case 'status_changed':
      return (
        <p className="text-center text-[11px] tracking-wide text-zinc-400 uppercase">
          {str(p['status']).replace('_', ' ')}
          {p['reason'] ? ` · ${str(p['reason'])}` : ''}
        </p>
      )
    default:
      return null // cost updates show in the header
  }
}

/** The live log of a run (specs/04 §4): follows new lines while I'm at the bottom. */
export function RunLog({ runId }: { runId: string }) {
  const log = useRunLog(runId)
  const end = useRef<HTMLDivElement>(null)
  const count = log.data?.items.length ?? 0

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'end' })
  }, [count])

  if (log.isPending) return <p className="text-zinc-500">Loading the log…</p>
  if (log.isError)
    return (
      <p role="alert" className="text-red-600">
        {log.error.message}
      </p>
    )
  return (
    <ol aria-label="Run log" className="flex flex-col gap-2.5 text-[13px]">
      {log.data.items.map((line) => (
        <li key={line.seq} className="flex flex-col">
          <Line line={line} />
        </li>
      ))}
      <div ref={end} />
    </ol>
  )
}
