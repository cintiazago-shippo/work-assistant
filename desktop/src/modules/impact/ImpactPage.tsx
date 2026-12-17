import { Award, ExternalLink, RefreshCw } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { EmptyState } from '@/shared/ui/EmptyState'
import { Tabs } from '@/shared/ui/Tabs'

import {
  type Delivery,
  type ImportStatus,
  type JiraTicket,
  type Numbers,
  type ReviewDone,
  useDeliveries,
  useImportStatus,
  useRefresh,
  useReviews,
  useSummary,
  useTickets,
} from './api'
import { RatingChip, ratingLine } from './RatingChip'
import { ago, duration, type PeriodKind, PERIODS, type Range, rangeLabel, ranges } from './periods'

type Tab = 'prs' | 'tickets' | 'reviews'

/**
 * Impact (F8, S3.5.1): what I delivered in a period — my merged PRs and the PRs I reviewed,
 * with size and flow, imported from GitHub (read-only). The full design arrives in S3.5.4.
 */
export function ImpactPage() {
  const [kind, setKind] = useState<PeriodKind>('last_month')
  const [custom, setCustom] = useState<Range>(() => ranges('last_month').current)
  const [compare, setCompare] = useState(true)
  const [tab, setTab] = useState<Tab>('prs')
  const period = ranges(kind, new Date(), custom)
  const status = useImportStatus()
  const deliveries = useDeliveries(period.current)
  const reviews = useReviews(period.current)
  const tickets = useTickets(period.current)
  const summary = useSummary(period, compare)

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
        <div className="ml-auto">
          <SyncStatus status={status.data} />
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
          <SummaryTiles
            numbers={summary.data?.numbers}
            previous={compare ? summary.data?.previous : null}
            pending={summary.isPending}
          />
          <Tabs
            label="Impact"
            tabs={[
              { id: 'prs', label: 'PRs merged', badge: deliveries.data?.length },
              { id: 'tickets', label: 'Tickets', badge: tickets.data?.length },
              { id: 'reviews', label: 'Reviews', badge: reviews.data?.length },
            ]}
            value={tab}
            onChange={setTab}
          >
            {tab === 'prs' ? (
              <PrTable
                items={deliveries.data}
                pending={deliveries.isPending}
                error={deliveries.isError}
              />
            ) : tab === 'tickets' ? (
              <TicketTable
                items={tickets.data}
                pending={tickets.isPending}
                error={tickets.isError}
              />
            ) : (
              <ReviewTable
                items={reviews.data}
                pending={reviews.isPending}
                error={reviews.isError}
              />
            )}
          </Tabs>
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

function PrTable({
  items,
  pending,
  error,
}: {
  items?: Delivery[]
  pending: boolean
  error: boolean
}) {
  if (!items || items.length === 0)
    return <Loading pending={pending} error={error} empty="No PRs merged in this period." />
  return (
    <table className="w-full text-[13px]" aria-label="PRs merged">
      <thead>
        <tr>
          <th className={th}>PR</th>
          <th className={th}>Level</th>
          <th className={th}>Repo</th>
          <th className={cn(th, 'text-right')}>+/−</th>
          <th className={cn(th, 'text-right')}>Files</th>
          <th className={cn(th, 'text-right')}>Tests</th>
          <th className={cn(th, 'text-right')}>Cycle time</th>
          <th className={cn(th, 'text-right')}>Rounds</th>
          <th className={th}>Merged</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-zinc-100 dark:divide-zinc-900">
        {items.map((d) => (
          <tr key={d.id} aria-label={d.title}>
            <td className={td}>
              <a
                href={d.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 hover:underline"
              >
                {d.title}
                <ExternalLink className="size-3 text-zinc-400" aria-hidden />
              </a>
              {d.stacked && <span className="ml-1.5 text-xs text-zinc-500">stacked</span>}
              {(d.jira_keys.length > 0 || d.task) && (
                <div className="text-xs text-zinc-500">
                  {d.jira_keys.join(', ')}
                  {d.jira_keys.length > 0 && d.task ? ' · ' : ''}
                  {d.task && `task: ${d.task.title}`}
                </div>
              )}
            </td>
            <td className={td}>
              <RatingChip item={d} />
            </td>
            <td className={cn(td, 'text-zinc-600 dark:text-zinc-400')}>{d.repo.split('/')[1]}</td>
            <td className={cn(td, 'text-right whitespace-nowrap')}>
              <span className="text-emerald-700 dark:text-emerald-400">+{d.additions}</span>{' '}
              <span className="text-rose-700 dark:text-rose-400">−{d.deletions}</span>
            </td>
            <td className={cn(td, 'text-right')}>{d.files}</td>
            <td className={cn(td, 'text-right')}>{d.test_files}</td>
            <td className={cn(td, 'text-right')}>{duration(d.cycle_time_s)}</td>
            <td className={cn(td, 'text-right')} title={d.reviewers.join(', ')}>
              {d.review_rounds}
            </td>
            <td className={cn(td, 'whitespace-nowrap text-zinc-600 dark:text-zinc-400')}>
              {new Date(d.merged_at).toLocaleDateString('en-US', {
                month: 'short',
                day: 'numeric',
              })}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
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

const ROLE_LABEL: Record<string, string> = {
  assignee: 'assignee',
  copilot: 'copilot',
  via_pr: 'via my PR',
}

function TicketTable({
  items,
  pending,
  error,
}: {
  items?: JiraTicket[]
  pending: boolean
  error: boolean
}) {
  if (!items || items.length === 0)
    return <Loading pending={pending} error={error} empty="No Jira tickets done in this period." />
  return (
    <table className="w-full text-[13px]" aria-label="Tickets">
      <thead>
        <tr>
          <th className={th}>Ticket</th>
          <th className={th}>Level</th>
          <th className={th}>Type</th>
          <th className={cn(th, 'text-right')}>Points</th>
          <th className={th}>Epic</th>
          <th className={th}>Role</th>
          <th className={th}>PRs</th>
          <th className={th}>Done</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-zinc-100 dark:divide-zinc-900">
        {items.map((t) => (
          <tr key={t.id} aria-label={`${t.key} ${t.title}`}>
            <td className={td}>
              <a href={t.url} target="_blank" rel="noreferrer" className="hover:underline">
                <span className="font-medium">{t.key}</span> {t.title}
              </a>
              {t.task && <div className="text-xs text-zinc-500">task: {t.task.title}</div>}
            </td>
            <td className={td}>
              <RatingChip item={{ ...t, title: `${t.key} ${t.title}` }} />
            </td>
            <td className={td}>{t.issue_type}</td>
            <td className={cn(td, 'text-right')}>{t.points ?? '—'}</td>
            <td
              className={cn(td, 'text-zinc-600 dark:text-zinc-400')}
              title={t.epic_title ?? undefined}
            >
              {t.epic_key ?? '—'}
            </td>
            <td className={td}>{ROLE_LABEL[t.role] ?? t.role}</td>
            <td className={td}>
              {t.prs.length === 0
                ? '—'
                : t.prs.map((p) => (
                    <a
                      key={p.external_id}
                      href={p.url}
                      target="_blank"
                      rel="noreferrer"
                      className="mr-2 hover:underline"
                      title={p.title}
                    >
                      #{p.external_id.split('#')[1]}
                    </a>
                  ))}
            </td>
            <td className={cn(td, 'whitespace-nowrap text-zinc-600 dark:text-zinc-400')}>
              {new Date(t.resolved_at).toLocaleDateString('en-US', {
                month: 'short',
                day: 'numeric',
              })}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
