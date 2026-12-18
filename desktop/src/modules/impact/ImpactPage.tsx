import { Award, Play, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { isMac } from '@/shared/lib/platform'
import { cn } from '@/shared/ui/cn'
import { DetailsPanel } from '@/shared/ui/DetailsPanel'
import { EmptyState } from '@/shared/ui/EmptyState'
import { Tabs } from '@/shared/ui/Tabs'

import {
  type ImportStatus,
  type Numbers,
  type Report,
  type ReviewDone,
  useDeck,
  useImportStatus,
  useRefresh,
  useReport,
  useReviews,
  useSummary,
} from './api'
import { DeliveryPanel } from './DeliveryPanel'
import { ExportDeck } from './ExportDeck'
import { ByComplexity, ByEpic } from './Groups'
import { Overview } from './Overview'
import { PresentMode } from './PresentMode'
import { ratingLine } from './RatingChip'
import { WhatsNext } from './WhatsNext'
import { ago, duration, type PeriodKind, PERIODS, type Range, rangeLabel, ranges } from './periods'

type Tab = 'overview' | 'epics' | 'complexity' | 'reviews'

/**
 * Impact (F8): what I delivered in a period, from GitHub, Jira and this app (read-only) —
 * the summary, the complexity of my deliveries with weighted delivery, the highlights I curate,
 * every delivery by epic and by complexity, my reviews, and a panel for one delivery (S3.5.4).
 */
export function ImpactPage() {
  const [kind, setKind] = useState<PeriodKind>('last_month')
  const [custom, setCustom] = useState<Range>(() => ranges('last_month').current)
  const [compare, setCompare] = useState(true)
  const [tab, setTab] = useState<Tab>('overview')
  const [selected, setSelected] = useState<string | null>(null)
  const period = ranges(kind, new Date(), custom)
  const status = useImportStatus()
  const reviews = useReviews(period.current)
  const summary = useSummary(period, compare)
  const report = useReport(period, compare)
  const open = report.data?.deliveries.find((d) => d.id === selected)
  const [presenting, setPresenting] = useState(false)
  const deck = useDeck(period, compare, presenting)
  const stopPresenting = useCallback(() => setPresenting(false), [])

  // ⌘⇧P (Ctrl+Shift+P) presents the period (S3.5.5)
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const mod = isMac() ? event.metaKey : event.ctrlKey
      if (mod && event.shiftKey && event.key.toLowerCase() === 'p') {
        event.preventDefault()
        setPresenting(true)
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  // Esc closes the delivery panel (a popover or note editor closes first: they stop it)
  useEffect(() => {
    if (!selected) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.defaultPrevented) setSelected(null)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [selected])

  const never = status.data && !status.data.backfilled && !status.data.running
  return (
    <div className="mx-auto max-w-5xl space-y-4 py-6">
      <header className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Period" className="flex flex-wrap gap-1">
          {PERIODS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={kind === p.id}
              onClick={() => setKind(p.id)}
              className={cn(
                'h-8 rounded-md border px-2.5 text-[13px]',
                kind === p.id
                  ? 'border-indigo-600 bg-indigo-600 text-white'
                  : 'border-zinc-300 text-zinc-700 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-900',
              )}
            >
              {p.label}
            </button>
          ))}
        </div>
        {kind === 'custom' ? (
          <div className="flex items-center gap-1 text-[13px]">
            <input
              type="date"
              aria-label="From"
              value={custom.from}
              max={custom.to}
              onChange={(e) => e.target.value && setCustom({ ...custom, from: e.target.value })}
              className="h-8 rounded-md border border-zinc-300 px-1.5 dark:border-zinc-700 dark:bg-zinc-900"
            />
            <span>–</span>
            <input
              type="date"
              aria-label="To"
              value={custom.to}
              min={custom.from}
              onChange={(e) => e.target.value && setCustom({ ...custom, to: e.target.value })}
              className="h-8 rounded-md border border-zinc-300 px-1.5 dark:border-zinc-700 dark:bg-zinc-900"
            />
          </div>
        ) : (
          <span className="text-[13px] text-zinc-500">{rangeLabel(period.current)}</span>
        )}
        <label className="flex items-center gap-1.5 text-[13px] text-zinc-600 dark:text-zinc-400">
          <input
            type="checkbox"
            checked={compare}
            onChange={(e) => setCompare(e.target.checked)}
            className="size-4 accent-indigo-600"
          />
          Compare with the previous period
        </label>
        <div className="ml-auto flex items-start gap-2">
          <SyncStatus status={status.data} />
          <ExportDeck period={period} compare={compare} />
          <button
            type="button"
            onClick={() => setPresenting(true)}
            aria-keyshortcuts={isMac() ? 'Meta+Shift+P' : 'Control+Shift+P'}
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-indigo-600 px-3 text-[13px] font-medium text-white hover:bg-indigo-700"
          >
            <Play className="size-3.5 fill-current" aria-hidden />
            Present
            <span className="text-xs opacity-70">{isMac() ? '⌘⇧P' : 'Ctrl+Shift+P'}</span>
          </button>
        </div>
      </header>

      {never ? (
        <EmptyState
          icon={Award}
          title="What you delivered, from GitHub"
          action={<RefreshButton status={status.data} label="Import from GitHub" />}
        >
          Impact reads your merged PRs and the PRs you reviewed in your organizations through your{' '}
          <code>gh</code> login — read-only, nothing is written to GitHub. The first import reads
          the last 6 months; then it updates every morning.
        </EmptyState>
      ) : (
        <>
          <RatingNote report={report.data} />
          <Tabs
            label="Impact"
            tabs={[
              { id: 'overview', label: 'Overview' },
              { id: 'epics', label: 'By epic', badge: report.data?.epics.length },
              { id: 'complexity', label: 'By complexity' },
              { id: 'reviews', label: 'Reviews', badge: reviews.data?.length },
            ]}
            value={tab}
            onChange={setTab}
          >
            {tab === 'reviews' ? (
              <ReviewTable
                items={reviews.data}
                pending={reviews.isPending}
                error={reviews.isError}
              />
            ) : !report.data ? (
              <Loading
                pending={report.isPending}
                error={report.isError}
                empty="Nothing delivered in this period."
              />
            ) : tab === 'overview' ? (
              <div className="flex flex-col gap-4">
                <SummaryTiles
                  numbers={summary.data?.numbers}
                  previous={compare ? summary.data?.previous : null}
                  pending={summary.isPending}
                />
                <Overview report={report.data} onOpen={setSelected} onTab={setTab} />
                <WhatsNext period={period} label={rangeLabel(period.current)} />
              </div>
            ) : tab === 'epics' ? (
              <ByEpic report={report.data} selected={selected} onOpen={setSelected} />
            ) : (
              <ByComplexity report={report.data} selected={selected} onOpen={setSelected} />
            )}
          </Tabs>
          {presenting && (
            <PresentMode
              deck={deck.data}
              pending={deck.isPending}
              error={deck.isError}
              onClose={stopPresenting}
            />
          )}
          {open && (
            <DetailsPanel>
              <DeliveryPanel d={open} onClose={() => setSelected(null)} />
            </DetailsPanel>
          )}
        </>
      )}
    </div>
  )
}

function RefreshButton({ status, label = 'Refresh' }: { status?: ImportStatus; label?: string }) {
  const refresh = useRefresh()
  const running = status?.running || refresh.isPending
  return (
    <Button onClick={() => refresh.mutate()} disabled={running}>
      <RefreshCw className={cn('size-3.5', running && 'animate-spin')} aria-hidden />
      {label}
    </Button>
  )
}

function SyncStatus({ status }: { status?: ImportStatus }) {
  if (!status) return null
  const line = status.running
    ? (status.step ?? 'Importing…')
    : status.last_success_at
      ? `Synced ${ago(status.last_success_at)}`
      : null
  const rating = ratingLine(status.rating)
  return (
    <div className="flex items-center gap-2">
      <div className="text-right text-xs" role="status">
        {rating && <div className="text-zinc-500">{rating}</div>}
        {line && <div className="text-zinc-500">{line}</div>}
        {status.last_error && !status.running && (
          <div className="max-w-80 text-amber-700 dark:text-amber-400">{status.last_error}</div>
        )}
        {status.jira_error && !status.running && (
          <div className="max-w-80 text-amber-700 dark:text-amber-400">{status.jira_error}</div>
        )}
      </div>
      {status.backfilled || status.running ? <RefreshButton status={status} /> : null}
    </div>
  )
}

interface Tile {
  label: string
  value: (n: Numbers) => number | null
  format?: (v: number) => string
  /** Lower is better (cycle time, rounds). */
  lowerIsBetter?: boolean
}

const TILES: Tile[] = [
  { label: 'PRs merged', value: (n) => n.prs_merged },
  { label: 'Tickets done', value: (n) => n.tickets_done },
  { label: 'PRs reviewed', value: (n) => n.prs_reviewed },
  { label: 'Tasks done', value: (n) => n.tasks_done },
  { label: 'Repos', value: (n) => n.repos },
  {
    label: 'Lines changed',
    value: (n) => n.additions + n.deletions,
    format: (v) => v.toLocaleString('en-US'),
  },
  { label: 'Files', value: (n) => n.files },
  { label: 'Tests', value: (n) => n.tests_pct, format: (v) => `${v}%` },
  {
    label: 'Median cycle time',
    value: (n) => n.median_cycle_time_s,
    format: (v) => duration(v),
    lowerIsBetter: true,
  },
  {
    label: 'Median review rounds',
    value: (n) => n.median_review_rounds,
    format: (v) => (Number.isInteger(v) ? String(v) : v.toFixed(1)),
    lowerIsBetter: true,
  },
  { label: 'Agent runs', value: (n) => n.agent_runs },
  {
    label: 'Agent cost',
    value: (n) => n.agent_cost_usd,
    format: (v) => `$${v.toFixed(2)}`,
    lowerIsBetter: true,
  },
]

function SummaryTiles({
  numbers,
  previous,
  pending,
}: {
  numbers?: Numbers
  previous?: Numbers | null
  pending: boolean
}) {
  return (
    <section aria-label="Summary" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {TILES.map((tile) => {
        const value = numbers ? tile.value(numbers) : null
        const before = previous ? tile.value(previous) : null
        const show = (v: number | null) => (v === null ? '—' : (tile.format ?? String)(v))
        const change = value !== null && before !== null ? value - before : null
        const better = change !== null && change !== 0 && change < 0 === !!tile.lowerIsBetter
        return (
          <div
            key={tile.label}
            className="rounded-lg border border-zinc-200 px-3 py-2 dark:border-zinc-800"
          >
            <div className="text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
              {tile.label}
            </div>
            <div className="text-xl font-semibold">{pending ? '…' : show(value)}</div>
            {previous && (
              <div
                className={cn(
                  'text-xs',
                  change === null || change === 0
                    ? 'text-zinc-500'
                    : better
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-rose-700 dark:text-rose-400',
                )}
              >
                {change === null || change === 0
                  ? `same as before (${show(before)})`
                  : `${change > 0 ? '▲' : '▼'} from ${show(before)}`}
              </div>
            )}
          </div>
        )
      })}
    </section>
  )
}

const th = 'px-2 py-1.5 text-left text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'
const td = 'px-2 py-1.5 align-top'

function Loading({ pending, error, empty }: { pending: boolean; error: boolean; empty: string }) {
  if (pending) return <p className="py-6 text-center text-[13px] text-zinc-500">Loading…</p>
  if (error)
    return (
      <p role="alert" className="py-6 text-center text-[13px] text-red-600">
        Couldn&apos;t load this.
      </p>
    )
  return <p className="py-6 text-center text-[13px] text-zinc-500">{empty}</p>
}

const STATE_LABEL: Record<string, string> = {
  APPROVED: 'approved',
  CHANGES_REQUESTED: 'changes requested',
  COMMENTED: 'commented',
}

function ReviewTable({
  items,
  pending,
  error,
}: {
  items?: ReviewDone[]
  pending: boolean
  error: boolean
}) {
  if (!items || items.length === 0)
    return <Loading pending={pending} error={error} empty="No reviews in this period." />
  return (
    <table className="w-full text-[13px]" aria-label="Reviews">
      <thead>
        <tr>
          <th className={th}>PR</th>
          <th className={th}>Author</th>
          <th className={th}>My review</th>
          <th className={cn(th, 'text-right')}>Comments</th>
          <th className={cn(th, 'text-right')}>First response</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-zinc-100 dark:divide-zinc-900">
        {items.map((r) => (
          <tr key={r.id} aria-label={r.title}>
            <td className={td}>
              <a href={r.url} target="_blank" rel="noreferrer" className="hover:underline">
                {r.title}
              </a>
              <span className="ml-1.5 text-xs text-zinc-500">{r.repo.split('/')[1]}</span>
            </td>
            <td className={td}>{r.author}</td>
            <td className={td}>{r.states.map((s) => STATE_LABEL[s] ?? s).join(', ')}</td>
            <td className={cn(td, 'text-right')}>{r.comments}</td>
            <td className={cn(td, 'text-right')}>{duration(r.first_response_s)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** "Ratings: AI-assisted, reviewed by me · 3 not rated yet" (IMP-FR-22's wording, F8). */
function RatingNote({ report }: { report?: Report }) {
  if (!report) return null
  const unrated = report.complexity.unrated
  return (
    <p className="text-xs text-zinc-500">
      Ratings: AI-assisted, reviewed by me
      {unrated > 0 && ` · ${unrated} not rated yet`}
    </p>
  )
}
