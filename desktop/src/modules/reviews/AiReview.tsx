import { ExternalLink, Loader2, Sparkles, X } from 'lucide-react'
import { Link } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import {
  type AiReview,
  type Finding,
  type ReviewItem,
  useAiReview,
  useCancelAiReview,
  useRunLog,
  useStartAiReview,
} from './api'

const MODEL: Record<string, string> = { opus: 'Opus', sonnet: 'Sonnet' }
const money = (usd: number | null | undefined) => (usd == null ? '' : `$${usd.toFixed(2)}`)
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

export const SEVERITY: Record<string, string> = {
  blocker: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  major: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
  minor: 'bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  nit: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
}
const RISK: Record<string, string> = {
  low: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  medium: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
  high: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
}
const CATEGORY: Record<string, string> = {
  bug: 'bug',
  security: 'security',
  performance: 'performance',
  test_gap: 'test gap',
  style: 'style',
}

/**
 * The queue's AI review column (S5.3, design S5.0): *AI review* · *Running…* · findings and
 * risk · *For an older commit · Run again* · *Failed · Retry*. Opening one shows it in the
 * details panel.
 */
export function AiCell({ item, onOpen }: { item: ReviewItem; onOpen: () => void }) {
  const start = useStartAiReview()
  const ai = item.ai
  const run = () => start.mutate(item.id, { onSuccess: onOpen })
  const small = 'h-7 px-2 text-xs'

  if (!ai || ai.state === 'cancelled') {
    return (
      <Button
        className={small}
        onClick={run}
        disabled={start.isPending}
        aria-label={`AI review ${item.title}`}
      >
        <Sparkles className="size-3.5" aria-hidden />
        {start.isPending ? 'Starting…' : ai ? 'Run again' : 'AI review'}
      </Button>
    )
  }
  if (ai.state === 'running') {
    return (
      <button
        type="button"
        onClick={onOpen}
        className="flex items-center gap-1 text-xs font-medium text-orange-800 hover:underline dark:text-orange-300"
      >
        <Loader2 className="size-3.5 animate-spin" aria-hidden />
        Running…
      </button>
    )
  }
  if (ai.state === 'failed') {
    return (
      <span className="flex items-center gap-1 text-xs">
        <button
          type="button"
          onClick={onOpen}
          title={ai.error ?? undefined}
          className="text-red-700 hover:underline dark:text-red-400"
        >
          Failed
        </button>
        ·
        <button
          type="button"
          onClick={run}
          disabled={start.isPending}
          className="font-medium hover:underline"
        >
          Retry
        </button>
      </span>
    )
  }
  if (ai.stale) {
    return (
      <span className="block text-xs">
        <button
          type="button"
          onClick={onOpen}
          className="block text-zinc-600 hover:underline dark:text-zinc-400"
        >
          For an older commit
        </button>
        <button
          type="button"
          onClick={run}
          disabled={start.isPending}
          className="font-medium text-indigo-700 hover:underline dark:text-indigo-300"
        >
          Run again
        </button>
      </span>
    )
  }
  return (
    <button type="button" onClick={onOpen} className="block text-left text-xs hover:underline">
      <span className="block font-medium text-indigo-800 dark:text-indigo-300">
        {plural(ai.findings, 'finding')} · risk {ai.risk}
      </span>
      <span className="block text-zinc-500">
        {MODEL[ai.model] ?? ai.model} · {money(ai.cost_usd)}
      </span>
    </button>
  )
}

/** The details panel for one PR's AI review: its live log while it runs, then the result. */
export function AiPanel({ item, onClose }: { item: ReviewItem; onClose: () => void }) {
  const review = useAiReview(item.id)
  const data = review.data
  return (
    <section
      aria-label={`AI review of ${item.title}`}
      className="flex min-h-0 flex-col gap-3 overflow-auto p-4 text-[13px]"
    >
      <header className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold">AI review</h2>
          <p className="truncate text-xs text-zinc-500">
            {item.repo} #{item.number} · {item.title}
          </p>
        </div>
        <button
          type="button"
          aria-label="Close the AI review"
          onClick={onClose}
          className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <X className="size-4" aria-hidden />
        </button>
      </header>
      {review.isPending && <p className="text-zinc-500">Loading…</p>}
      {data === null && <p className="text-zinc-500">No AI review of this PR yet.</p>}
      {data?.state === 'running' && <Running item={item} review={data} />}
      {data && data.state !== 'running' && <Result item={item} review={data} />}
      <a
        href={item.url}
        target="_blank"
        rel="noreferrer"
        className="inline-flex items-center gap-1 text-xs text-zinc-600 hover:underline dark:text-zinc-400"
      >
        <ExternalLink className="size-3.5" aria-hidden />
        Open on GitHub
      </a>
    </section>
  )
}

function Running({ item, review }: { item: ReviewItem; review: AiReview }) {
  const log = useRunLog(review.run_id)
  const cancel = useCancelAiReview()
  const lines = (log.data?.items ?? [])
    .flatMap((line) => {
      const p = line.payload as Record<string, unknown>
      if (line.kind === 'message' && typeof p['text'] === 'string') return [String(p['text'])]
      if (line.kind === 'tool_call') {
        const input = (p['input'] ?? {}) as Record<string, unknown>
        const what = input['command'] ?? input['file_path'] ?? input['pattern'] ?? ''
        return [`› ${String(p['tool'])} ${String(what)}`.trim()]
      }
      return []
    })
    .filter((text) => !text.startsWith('Review:'))
    .slice(-8)
  return (
    <div className="space-y-2 rounded-lg border border-orange-200 bg-orange-50/50 p-3 dark:border-orange-900 dark:bg-orange-950/30">
      <div className="flex items-center gap-2">
        <Loader2 className="size-4 animate-spin text-orange-700" aria-hidden />
        <span className="font-medium">Reviewing…</span>
        <span className="flex-1" />
        <Link
          to={`/agents?run=${review.run_id}`}
          className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
        >
          Open the run
        </Link>
        <Button
          variant="ghost"
          className="h-7 px-2 text-xs"
          onClick={() => cancel.mutate(item.id)}
          disabled={cancel.isPending}
        >
          Cancel
        </Button>
      </div>
      <p className="text-xs text-zinc-600 dark:text-zinc-400">{checkoutLine(review)}</p>
      <ol
        aria-label="Live log"
        className="space-y-0.5 font-mono text-[11px] text-zinc-600 dark:text-zinc-400"
      >
        {lines.map((text, n) => (
          <li key={n} className="truncate">
            {text}
          </li>
        ))}
      </ol>
    </div>
  )
}

function checkoutLine(review: AiReview): string {
  return review.checkout
    ? 'Reading the code in a read-only checkout of the PR.'
    : `Diff only: ${review.checkout_note ?? 'no checkout'}.`
}

function Result({ item, review }: { item: ReviewItem; review: AiReview }) {
  const start = useStartAiReview()
  const byFile = new Map<string, Finding[]>()
  for (const f of review.findings) byFile.set(f.file, [...(byFile.get(f.file) ?? []), f])
  return (
    <div className="flex flex-col gap-3">
      {review.state === 'failed' && (
        <p role="alert" className="text-red-700 dark:text-red-400">
          The AI review failed: {review.error}
        </p>
      )}
      {review.state === 'cancelled' && (
        <p className="text-zinc-500">The AI review was cancelled.</p>
      )}
      {review.state === 'done' && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            {review.risk && (
              <span
                className={cn(
                  'rounded-full px-2 py-0.5 text-[11px] font-semibold',
                  RISK[review.risk],
                )}
              >
                Risk: {review.risk}
              </span>
            )}
            {review.stale && (
              <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-[11px] font-semibold text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                For an older commit
              </span>
            )}
          </div>
          <p>{review.summary}</p>
          {review.risk_reason && (
            <p className="text-zinc-600 dark:text-zinc-400">{review.risk_reason}</p>
          )}
        </>
      )}
      <p className="text-xs text-zinc-500">
        Commit {review.head_sha.slice(0, 7)} · {MODEL[review.model] ?? review.model}
        {review.cost_usd != null && ` · ${money(review.cost_usd)}`} ·{' '}
        {review.checkout
          ? 'read the code in a read-only checkout'
          : `diff only (${review.checkout_note ?? 'no checkout'})`}
      </p>
      {review.state === 'done' && review.findings.length === 0 && (
        <p className="text-zinc-600 dark:text-zinc-400">No findings.</p>
      )}
      {[...byFile].map(([file, findings]) => (
        <section key={file} aria-label={file} className="space-y-2">
          <h3 className="font-mono text-xs font-semibold break-all">{file}</h3>
          <ul className="space-y-2">
            {findings.map((f) => (
              <li
                key={f.id}
                className="space-y-1 rounded-lg border border-zinc-200 p-2.5 dark:border-zinc-800"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={cn(
                      'rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize',
                      SEVERITY[f.severity],
                    )}
                  >
                    {f.severity} · {CATEGORY[f.category] ?? f.category}
                  </span>
                  <span className="text-xs text-zinc-500">
                    {f.on_diff ? `line ${f.line}` : `file note · line ${f.line} isn't in the diff`}
                  </span>
                </div>
                <p>{f.message}</p>
                <p className="text-xs text-zinc-600 dark:text-zinc-400">
                  Suggested comment: “{f.suggested_comment}”
                </p>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <Button
        className="self-start"
        onClick={() => start.mutate(item.id)}
        disabled={start.isPending}
      >
        <Sparkles className="size-3.5" aria-hidden />
        {start.isPending ? 'Starting…' : 'Run again'}
      </Button>
    </div>
  )
}
