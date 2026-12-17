import { ChevronDown, ChevronRight, ExternalLink } from 'lucide-react'
import { useState } from 'react'

import { cn } from '@/shared/ui/cn'

import type { EpicGroup, Report, ReportDelivery } from './api'
import { duration } from './periods'
import { byComplexity, shortDate } from './report'
import { chipBase, level, RatingChip } from './RatingChip'

const th = 'px-2.5 py-1.5 text-left text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'
const td = 'px-2.5 py-2 align-top'

/** By epic (IMP-FR-15, M3.5-D5, D22): a group per epic, project or repo, with a table each. */
export function ByEpic({
  report,
  selected,
  onOpen,
}: {
  report: Report
  selected: string | null
  onOpen: (id: string) => void
}) {
  const byId = new Map(report.deliveries.map((d) => [d.id, d]))
  const [open, setOpen] = useState<Set<string>>(
    () => new Set(report.epics.slice(0, 3).map((g) => `${g.kind}-${g.key}`)),
  )
  if (report.epics.length === 0)
    return (
      <p className="py-6 text-center text-[13px] text-zinc-500">
        Nothing delivered in this period.
      </p>
    )
  return (
    <div className="flex flex-col gap-4">
      {report.epics.map((g) => {
        const id = `${g.kind}-${g.key}`
        const expanded = open.has(id)
        const header = g.header_id ? byId.get(g.header_id) : undefined
        const rows = g.delivery_ids.map((i) => byId.get(i)).filter((d): d is ReportDelivery => !!d)
        return (
          <section key={id} aria-label={g.title} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-[15px] font-semibold">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() => {
                    const next = new Set(open)
                    if (expanded) next.delete(id)
                    else next.add(id)
                    setOpen(next)
                  }}
                  className="inline-flex items-center gap-1 hover:underline"
                >
                  {expanded ? (
                    <ChevronDown className="size-4" aria-hidden />
                  ) : (
                    <ChevronRight className="size-4" aria-hidden />
                  )}
                  {g.title}
                </button>
              </h2>
              {header && <HeaderEpic d={header} onOpen={onOpen} />}
              <span className="text-xs text-zinc-600 dark:text-zinc-400">
                {groupCounts(g, header)}
              </span>
              {g.url && (
                <a
                  href={g.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                >
                  Epic in Jira ↗
                </a>
              )}
            </div>
            {expanded &&
              (rows.length ? (
                <DeliveryTable items={rows} selected={selected} onOpen={onOpen} label={g.title} />
              ) : (
                <p className="text-xs text-zinc-500">
                  Only the Epic itself was delivered in this period.
                </p>
              ))}
          </section>
        )
      })}
    </div>
  )
}

function HeaderEpic({ d, onOpen }: { d: ReportDelivery; onOpen: (id: string) => void }) {
  const shown = level(d.rating.level)
  return (
    <button
      type="button"
      onClick={() => onOpen(d.id)}
      aria-label={`Open the Epic ${d.ref}`}
      className={cn(
        chipBase,
        shown?.chip ?? 'bg-zinc-100 font-medium text-zinc-500 dark:bg-zinc-800',
      )}
    >
      {shown?.label ?? 'Not rated'}
    </button>
  )
}

function groupCounts(g: EpicGroup, header?: ReportDelivery): string {
  const parts = []
  if (header) parts.push(`Epic done ${shortDate(header.done_at)}`)
  if (g.tickets) parts.push(`${g.tickets} ticket${g.tickets === 1 ? '' : 's'}`)
  parts.push(`${g.prs} PR${g.prs === 1 ? '' : 's'}`)
  if (g.repos.length) parts.push(`${g.repos.length} repo${g.repos.length === 1 ? '' : 's'}`)
  parts.push(`weighted ${g.weighted}${header ? ' (the Epic counts once)' : ''}`)
  return parts.join(' · ')
}

/** By complexity (IMP-FR-16): every delivery, hardest first. */
export function ByComplexity({
  report,
  selected,
  onOpen,
}: {
  report: Report
  selected: string | null
  onOpen: (id: string) => void
}) {
  if (report.deliveries.length === 0)
    return (
      <p className="py-6 text-center text-[13px] text-zinc-500">
        Nothing delivered in this period.
      </p>
    )
  return (
    <DeliveryTable
      items={byComplexity(report.deliveries)}
      selected={selected}
      onOpen={onOpen}
      label="Deliveries by complexity"
    />
  )
}

function DeliveryTable({
  items,
  selected,
  onOpen,
  label,
}: {
  items: ReportDelivery[]
  selected: string | null
  onOpen: (id: string) => void
  label: string
}) {
  return (
    <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
      <table className="w-full text-[13px]" aria-label={label}>
        <thead className="bg-zinc-50 dark:bg-zinc-900">
          <tr>
            <th className={cn(th, 'w-[44%]')}>Delivery</th>
            <th className={th}>Level</th>
            <th className={th}>Size</th>
            <th className={th}>Flow</th>
            <th className={th}>Done</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100 dark:divide-zinc-900">
          {items.map((d) => (
            <tr
              key={d.id}
              aria-label={d.title}
              aria-selected={selected === d.id}
              className={cn(selected === d.id && 'bg-indigo-50 dark:bg-indigo-950/40')}
            >
              <td className={td}>
                <div className="flex flex-col gap-0.5">
                  <span className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onOpen(d.id)}
                      className="text-left font-medium hover:underline"
                    >
                      {d.kind === 'ticket' && <span className="text-zinc-500">{d.ref}</span>}{' '}
                      {d.title}
                    </button>
                    <a
                      href={d.url}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={`${d.ref} on ${d.kind === 'ticket' ? 'Jira' : 'GitHub'}`}
                    >
                      <ExternalLink className="size-3 text-zinc-400" aria-hidden />
                    </a>
                    {d.pinned && (
                      <span className="text-[11px] font-semibold text-indigo-700 dark:text-indigo-300">
                        pinned
                      </span>
                    )}
                    {d.hidden && (
                      <span className="text-[11px] font-semibold text-zinc-500">hidden</span>
                    )}
                  </span>
                  <span className="text-xs text-zinc-500">
                    {d.kind === 'ticket'
                      ? d.prs.length
                        ? `${d.prs.length} PR${d.prs.length > 1 ? 's' : ''} · ${d.prs.map((p) => p.external_id.split('/')[1]?.replace('#', ' #')).join(', ')}`
                        : 'no PRs'
                      : d.ref.split('/')[1]?.replace('#', ' #')}
                    {d.rating.my_level &&
                      d.rating.ai_level &&
                      d.rating.my_level !== d.rating.ai_level && (
                        <span className="text-amber-700 dark:text-amber-400">
                          {' '}
                          · rated by me (AI said {level(d.rating.ai_level)?.label})
                        </span>
                      )}
                  </span>
                </div>
              </td>
              <td className={td}>
                <RatingChip item={d} />
              </td>
              <td className={cn(td, 'whitespace-nowrap text-zinc-700 dark:text-zinc-300')}>
                {d.kind === 'ticket' && d.prs.length === 0
                  ? '—'
                  : `+${d.additions.toLocaleString('en-US')} −${d.deletions.toLocaleString('en-US')} · ${d.files} files`}
              </td>
              <td className={cn(td, 'whitespace-nowrap text-zinc-700 dark:text-zinc-300')}>
                {d.cycle_time_s === null
                  ? '—'
                  : `${duration(d.cycle_time_s)} · ${d.review_rounds} round${d.review_rounds === 1 ? '' : 's'}`}
              </td>
              <td className={cn(td, 'whitespace-nowrap text-zinc-600 dark:text-zinc-400')}>
                {shortDate(d.done_at)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
