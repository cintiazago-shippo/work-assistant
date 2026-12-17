import { Pin } from 'lucide-react'
import { useState } from 'react'

import { cn } from '@/shared/ui/cn'

import { type LevelCounts, type Report, type ReportDelivery, useCurate, useLevels } from './api'
import { change, HIGHLIGHTS, highlights, linksLine, signalsLine } from './report'
import { chipBase, level, LEVELS } from './RatingChip'
import { duration } from './periods'

const SECTION = 'text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'
const CARD = 'rounded-xl border border-zinc-200 px-4 py-3.5 dark:border-zinc-800'

/** Overview (IMP-FR-13, 14, 15, 17): complexity, weighted delivery, highlights, groups, reviews. */
export function Overview({
  report,
  onOpen,
  onTab,
}: {
  report: Report
  onOpen: (id: string) => void
  onTab: (tab: 'epics' | 'reviews') => void
}) {
  return (
    <div className="flex flex-col gap-4">
      <section aria-label="Complexity" className="grid gap-3 md:grid-cols-[2fr_1fr]">
        <ComplexityBars report={report} />
        <Weighted report={report} />
      </section>
      <Highlights deliveries={report.deliveries} onOpen={onOpen} />
      <section aria-label="Where the work went" className="grid gap-3 md:grid-cols-[3fr_2fr]">
        <EpicSummary report={report} onAll={() => onTab('epics')} />
        <ReviewSummary report={report} onAll={() => onTab('reviews')} />
      </section>
    </div>
  )
}

function ComplexityBars({ report }: { report: Report }) {
  const [definitions, setDefinitions] = useState(false)
  const c = report.complexity
  return (
    <div className={cn(CARD, 'flex flex-col gap-3')}>
      <div className="flex items-center gap-2">
        <h2 className={cn(SECTION, 'flex-1')}>Complexity of what was delivered</h2>
        <button
          type="button"
          aria-expanded={definitions}
          onClick={() => setDefinitions(!definitions)}
          className="text-xs text-zinc-600 hover:underline dark:text-zinc-400"
        >
          What the levels mean
        </button>
      </div>
      {definitions && <Definitions />}
      <Bar label="Pull requests merged" counts={c.prs} />
      <Bar label="Jira tickets done" counts={c.tickets} />
      <div className="flex flex-wrap gap-3 text-xs text-zinc-600 dark:text-zinc-400">
        {LEVELS.map((l) => (
          <span key={l.id} className="inline-flex items-center gap-1.5">
            <span className={cn('size-2.5 rounded-sm', l.chip)} aria-hidden />
            {l.label}
          </span>
        ))}
      </div>
    </div>
  )
}

function Bar({ label, counts }: { label: string; counts: LevelCounts }) {
  const parts = LEVELS.map((l) => ({ ...l, n: counts[l.id] })).filter((p) => p.n > 0)
  const total = parts.reduce((s, p) => s + p.n, 0) + counts.unrated
  const aria = [
    ...parts.map((p) => `${p.label} ${p.n}`),
    ...(counts.unrated ? [`not rated ${counts.unrated}`] : []),
  ].join(', ')
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex text-[13px]">
        <span className="flex-1 font-medium">{label}</span>
        <span className="text-zinc-600 dark:text-zinc-400">{total}</span>
      </div>
      {total === 0 ? (
        <div className="h-[22px] rounded-md bg-zinc-100 dark:bg-zinc-900" />
      ) : (
        <div
          role="img"
          aria-label={`${label}: ${aria}`}
          className="flex h-[22px] gap-0.5 overflow-hidden rounded-md"
        >
          {parts.map((p) => (
            <div
              key={p.id}
              style={{ flex: `${p.n} 1 0` }}
              className={cn(
                'flex min-w-[22px] items-center justify-center text-[11px] font-bold',
                p.chip,
              )}
            >
              {p.n}
            </div>
          ))}
          {counts.unrated > 0 && (
            <div
              style={{ flex: `${counts.unrated} 1 0` }}
              className="flex min-w-[22px] items-center justify-center bg-zinc-100 text-[11px] font-bold text-zinc-500 dark:bg-zinc-800"
              title="Not rated yet"
            >
              {counts.unrated}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function Definitions() {
  const levels = useLevels()
  if (!levels.data) return null
  return (
    <dl className="grid gap-1.5 rounded-md bg-zinc-50 p-2.5 text-xs leading-snug text-zinc-700 dark:bg-zinc-950 dark:text-zinc-300">
      {levels.data.map((l) => (
        <div key={l.level}>
          <dt className="inline font-semibold">
            {l.label} ({l.weight})
          </dt>{' '}
          · <dd className="inline">{l.definition}</dd>
        </div>
      ))}
    </dl>
  )
}

function Weighted({ report }: { report: Report }) {
  const c = report.complexity
  const weighted = change(c.weighted, c.previous_weighted)
  const count = change(c.deliveries, c.previous_deliveries)
  const tickets = report.deliveries.filter((d) => d.kind === 'ticket').length
  const alone = c.deliveries - tickets
  return (
    <div className="flex flex-col gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50/60 px-4 py-3.5 dark:border-indigo-900 dark:bg-indigo-950/40">
      <h2 className={cn(SECTION, 'text-indigo-800 dark:text-indigo-300')}>Weighted delivery</h2>
      <div className="flex items-baseline gap-2">
        <span
          className="text-4xl font-semibold text-indigo-950 dark:text-indigo-100"
          data-testid="weighted"
        >
          {c.weighted}
        </span>
        {weighted && (
          <span
            className={cn(
              'text-[13px] font-medium',
              weighted.tone === 'up'
                ? 'text-emerald-700 dark:text-emerald-400'
                : weighted.tone === 'down'
                  ? 'text-rose-700 dark:text-rose-400'
                  : 'text-zinc-500',
            )}
          >
            {weighted.text}
          </span>
        )}
      </div>
      <div className="text-[13px] text-zinc-700 dark:text-zinc-300">
        from {c.deliveries} deliver{c.deliveries === 1 ? 'y' : 'ies'}
        {count && count.tone !== 'flat' ? ` · ${count.text} in count` : ''}
      </div>
      <div className="text-xs text-zinc-600 dark:text-zinc-400">
        {tickets} ticket{tickets === 1 ? '' : 's'} with their PRs, each counted once at the
        ticket&apos;s level · {alone} PR{alone === 1 ? '' : 's'} without a ticket
        {c.unrated > 0 && ` · ${c.unrated} not rated yet (counted 0)`}
      </div>
      <div className="mt-0.5 border-t border-indigo-100 pt-2 text-xs text-zinc-600 dark:border-indigo-900 dark:text-zinc-400">
        Low 1 · Medium 2 · High 3 · Very high 5, so a month of fewer, harder deliveries reads as
        more.
      </div>
    </div>
  )
}

function Highlights({
  deliveries,
  onOpen,
}: {
  deliveries: ReportDelivery[]
  onOpen: (id: string) => void
}) {
  const [all, setAll] = useState(false)
  const [showHidden, setShowHidden] = useState(false)
  const items = highlights(deliveries, { all, hidden: showHidden })
  const hidden = deliveries.filter((d) => d.hidden).length
  const visible = deliveries.length - hidden
  return (
    <section aria-label="Highlights" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className={SECTION}>Highlights</h2>
        <span className="flex-1 text-xs text-zinc-500">
          Top {HIGHLIGHTS}, hardest first · pinned ones on top and in the presentation · hidden ones
          never show there
        </span>
        {visible > HIGHLIGHTS && (
          <button
            type="button"
            onClick={() => setAll(!all)}
            className="text-xs text-zinc-600 hover:underline dark:text-zinc-400"
          >
            {all ? `Show top ${HIGHLIGHTS}` : `Show all ${visible}`}
          </button>
        )}
        {hidden > 0 && (
          <button
            type="button"
            onClick={() => setShowHidden(!showHidden)}
            className="text-xs text-zinc-600 hover:underline dark:text-zinc-400"
          >
            {showHidden ? 'Leave hidden out' : `Show ${hidden} hidden`}
          </button>
        )}
      </div>
      {items.length === 0 ? (
        <p className="rounded-xl border border-zinc-200 py-6 text-center text-[13px] text-zinc-500 dark:border-zinc-800">
          Nothing delivered in this period.
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-zinc-100 rounded-xl border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800">
          {items.map((d) => (
            <Highlight key={d.id} d={d} onOpen={onOpen} />
          ))}
        </ul>
      )}
    </section>
  )
}

function Highlight({ d, onOpen }: { d: ReportDelivery; onOpen: (id: string) => void }) {
  const curate = useCurate()
  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState(d.note ?? '')
  const shown = level(d.rating.level)
  return (
    <li
      aria-label={d.title}
      className={cn('flex items-start gap-3 px-3.5 py-3', d.hidden && 'opacity-60')}
    >
      <span
        className={cn(
          chipBase,
          'w-[76px] flex-none justify-center',
          shown?.chip ?? 'bg-zinc-100 font-medium text-zinc-500 dark:bg-zinc-800',
        )}
      >
        {shown?.label ?? 'Not rated'}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          {d.pinned && (
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300">
              <Pin className="size-3" aria-hidden />
              Pinned
            </span>
          )}
          {d.hidden && <span className="text-[11px] font-semibold text-zinc-500">Hidden</span>}
          <button
            type="button"
            onClick={() => onOpen(d.id)}
            className="text-left font-medium hover:underline"
          >
            {d.title}
          </button>
        </div>
        <div className="text-xs text-zinc-600 dark:text-zinc-400">
          {linksLine(d)}
          {d.task && ' · task in the app'}
        </div>
        {d.rating.reason && (
          <div className="text-[13px] text-zinc-700 dark:text-zinc-300">
            <span className="text-zinc-500">Why {shown?.label.toLowerCase()}:</span>{' '}
            {d.rating.reason}
          </div>
        )}
        <div className="text-xs text-zinc-500">{signalsLine(d)}</div>
        {editing ? (
          <form
            className="flex flex-col gap-1.5"
            onSubmit={(e) => {
              e.preventDefault()
              curate.mutate(
                { id: d.id, note, version: d.version },
                { onSuccess: () => setEditing(false) },
              )
            }}
          >
            <label className="flex flex-col gap-1 text-xs text-zinc-600 dark:text-zinc-400">
              My note for the presentation
              <textarea
                autoFocus
                rows={2}
                maxLength={280}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') {
                    e.stopPropagation()
                    setEditing(false)
                  }
                }}
                className="rounded-md border border-zinc-300 px-2 py-1.5 text-[13px] text-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
              />
            </label>
            <div className="flex gap-1.5">
              <button
                type="submit"
                className="h-7 rounded-md bg-indigo-600 px-2.5 text-xs font-medium text-white"
              >
                Save note
              </button>
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="h-7 rounded-md px-2.5 text-xs text-zinc-600"
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          d.note && (
            <div className="rounded-md border border-yellow-200 bg-yellow-50 px-2.5 py-1.5 text-[13px] text-zinc-900 dark:border-yellow-900 dark:bg-yellow-950/40 dark:text-zinc-100">
              My note: {d.note}
            </div>
          )
        )}
      </div>
      <div className="flex flex-none gap-0.5">
        {[
          {
            label: d.pinned ? 'Unpin' : 'Pin',
            run: () => curate.mutate({ id: d.id, pinned: !d.pinned }),
          },
          {
            label: 'Note',
            run: () => {
              setNote(d.note ?? '')
              setEditing(true)
            },
          },
          {
            label: d.hidden ? 'Show' : 'Hide',
            run: () => curate.mutate({ id: d.id, hidden: !d.hidden }),
          },
        ].map((a) => (
          <button
            key={a.label}
            type="button"
            aria-label={`${a.label} ${d.title}`}
            onClick={a.run}
            className="h-[30px] rounded-md px-2 text-xs text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800"
          >
            {a.label}
          </button>
        ))}
      </div>
    </li>
  )
}

function EpicSummary({ report, onAll }: { report: Report; onAll: () => void }) {
  const groups = [...report.epics].sort((a, b) => b.weighted - a.weighted).slice(0, 5)
  const max = Math.max(1, ...groups.map((g) => g.weighted))
  return (
    <div className={cn(CARD, 'flex flex-col gap-2.5')}>
      <div className="flex items-center">
        <h2 className={cn(SECTION, 'flex-1')}>By epic</h2>
        <button
          type="button"
          onClick={onAll}
          className="text-xs text-zinc-600 hover:underline dark:text-zinc-400"
        >
          All groups →
        </button>
      </div>
      {groups.length === 0 && <p className="text-[13px] text-zinc-500">Nothing yet.</p>}
      {groups.map((g) => (
        <div key={`${g.kind}-${g.key}`} className="flex items-center gap-2.5 text-[13px]">
          <span className="min-w-0 flex-[1_1_200px] truncate">{g.title}</span>
          <span className="w-[110px] flex-none text-xs text-zinc-500">
            {[
              g.tickets ? `${g.tickets} ticket${g.tickets > 1 ? 's' : ''}` : null,
              `${g.prs} PR${g.prs === 1 ? '' : 's'}`,
            ]
              .filter(Boolean)
              .join(' · ')}
          </span>
          <div className="h-2 flex-[1_1_140px] overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-900">
            <div
              className="h-full bg-indigo-500"
              style={{ width: `${Math.round((100 * g.weighted) / max)}%` }}
            />
          </div>
          <span className="w-8 flex-none text-right font-semibold">{g.weighted}</span>
        </div>
      ))}
      <div className="text-xs text-zinc-500">
        Bar and number: weighted delivery per group (a Done Epic counts once, with its children).
      </div>
    </div>
  )
}

function ReviewSummary({ report, onAll }: { report: Report; onAll: () => void }) {
  const r = report.reviews
  const top = r.by_author.slice(0, 3)
  const rest = r.by_author.slice(3)
  return (
    <div className={cn(CARD, 'flex flex-col gap-2.5')}>
      <div className="flex items-center">
        <h2 className={cn(SECTION, 'flex-1')}>Reviews I did</h2>
        <button
          type="button"
          onClick={onAll}
          className="text-xs text-zinc-600 hover:underline dark:text-zinc-400"
        >
          All {r.prs} →
        </button>
      </div>
      <div className="flex gap-5">
        {[
          [String(r.prs), 'PRs reviewed'],
          [String(r.comments), 'comments'],
          [
            r.median_first_response_s === null ? '—' : duration(r.median_first_response_s),
            'median first response',
          ],
        ].map(([value, label]) => (
          <div key={label} className="flex flex-col">
            <span className="text-xl font-semibold">{value}</span>
            <span className="text-xs text-zinc-600 dark:text-zinc-400">{label}</span>
          </div>
        ))}
      </div>
      {top.map((a) => (
        <div
          key={a.author}
          className="flex border-t border-zinc-100 pt-1.5 text-[13px] dark:border-zinc-900"
        >
          <span className="flex-1">{a.author}</span>
          <span className="text-zinc-600 dark:text-zinc-400">
            {a.prs} PR{a.prs === 1 ? '' : 's'} · {a.comments} comments
          </span>
        </div>
      ))}
      {rest.length > 0 && (
        <div className="flex border-t border-zinc-100 pt-1.5 text-[13px] dark:border-zinc-900">
          <span className="flex-1">
            {rest.length} other{rest.length === 1 ? '' : 's'}
          </span>
          <span className="text-zinc-600 dark:text-zinc-400">
            {rest.reduce((s, a) => s + a.prs, 0)} PRs · {rest.reduce((s, a) => s + a.comments, 0)}{' '}
            comments
          </span>
        </div>
      )}
    </div>
  )
}
