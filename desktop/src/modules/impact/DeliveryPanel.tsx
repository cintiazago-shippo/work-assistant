import { X } from 'lucide-react'
import { useState } from 'react'

import { cn } from '@/shared/ui/cn'

import { type ReportDelivery, useCurate } from './api'
import { duration } from './periods'
import { shortDate } from './report'
import { RatingChip, RatingDetails } from './RatingChip'

const SECTION = 'text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'

/**
 * One delivery, in the shell's right panel (IMP-FR-18): links and task, the rating with *My
 * level* and *Re-rate*, signals, its PRs with their levels, my note, *Pin* and *Hide*.
 */
export function DeliveryPanel({ d, onClose }: { d: ReportDelivery; onClose: () => void }) {
  return (
    <section aria-label={`Delivery: ${d.title}`} className="flex flex-col">
      <div className="flex h-12 items-center gap-2 border-b border-zinc-200 px-4 dark:border-zinc-800">
        <span className="flex-1 text-[13px] font-semibold">Delivery</span>
        <button
          type="button"
          aria-label="Close the delivery"
          onClick={onClose}
          className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>
      <div className="flex flex-col gap-4 p-4">
        <div className="flex flex-col gap-1.5">
          <h3 className="text-base font-semibold">{d.title}</h3>
          <div className="flex flex-wrap gap-2.5 text-xs">
            <a
              href={d.url}
              target="_blank"
              rel="noreferrer"
              className="text-indigo-600 hover:underline dark:text-indigo-400"
            >
              {d.kind === 'ticket'
                ? `${d.ref} in Jira ↗`
                : `${d.ref.replace('#', ' #')} on GitHub ↗`}
            </a>
            {d.task && (
              <span className="text-zinc-600 dark:text-zinc-400">Task: {d.task.title}</span>
            )}
            <span className="text-zinc-600 dark:text-zinc-400">
              {[
                d.issue_type,
                d.points !== null ? `${d.points} points` : null,
                `Done ${shortDate(d.done_at)}`,
              ]
                .filter(Boolean)
                .join(' · ')}
            </span>
          </div>
        </div>

        <section
          aria-label="Complexity"
          className="flex flex-col gap-2.5 rounded-lg border border-zinc-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900"
        >
          {d.rating.state === 'rated' ? (
            <RatingDetails key={d.id} item={d} />
          ) : (
            <div className="flex items-center gap-2 text-[13px] text-zinc-600 dark:text-zinc-400">
              <RatingChip item={d} />
              <span>{d.rating.state === 'rating' ? 'The AI is rating it.' : 'Not rated yet.'}</span>
            </div>
          )}
        </section>

        <section aria-label="Signals" className="flex flex-col gap-1.5">
          <h4 className={SECTION}>Signals</h4>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[13px]">
            <dt className="text-zinc-500">Size</dt>
            <dd>
              {d.kind === 'ticket' && d.prs.length === 0
                ? 'No PRs linked'
                : `+${d.additions.toLocaleString('en-US')} −${d.deletions.toLocaleString('en-US')} · ${d.files} file${d.files === 1 ? '' : 's'} (${d.test_files} test${d.test_files === 1 ? '' : 's'})`}
            </dd>
            <dt className="text-zinc-500">Spread</dt>
            <dd>
              {d.repos.length} repo{d.repos.length === 1 ? '' : 's'}
              {d.stacked ? ' · stacked PRs' : ''}
            </dd>
            <dt className="text-zinc-500">Cycle time</dt>
            <dd>
              {d.cycle_time_s === null
                ? '—'
                : `${duration(d.cycle_time_s)}, first commit to last merge`}
            </dd>
            <dt className="text-zinc-500">Review</dt>
            <dd>
              {d.review_rounds} round{d.review_rounds === 1 ? '' : 's'} · {d.review_comments}{' '}
              comment
              {d.review_comments === 1 ? '' : 's'} · {d.reviewers.length} reviewer
              {d.reviewers.length === 1 ? '' : 's'}
            </dd>
          </dl>
        </section>

        {d.kind === 'ticket' && (
          <section aria-label="Pull requests" className="flex flex-col gap-1.5">
            <h4 className={SECTION}>Pull requests</h4>
            {d.prs.length === 0 && <p className="text-[13px] text-zinc-500">None linked.</p>}
            {d.prs.map((p) => (
              <div key={p.id} className="flex items-start gap-2">
                <RatingChip item={p} />
                <a
                  href={p.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-[13px] text-indigo-600 hover:underline dark:text-indigo-400"
                >
                  {p.external_id.replace('#', ' #')} · {p.title}
                </a>
              </div>
            ))}
          </section>
        )}

        <Curation key={d.id} d={d} />
      </div>
    </section>
  )
}

function Curation({ d }: { d: ReportDelivery }) {
  const curate = useCurate()
  const [note, setNote] = useState(d.note ?? '')
  const dirty = note.trim() !== (d.note ?? '')
  return (
    <section aria-label="For the presentation" className="flex flex-col gap-2">
      <h4 className={SECTION}>For the presentation</h4>
      <form
        className="flex flex-col gap-1.5"
        onSubmit={(e) => {
          e.preventDefault()
          curate.mutate({ id: d.id, note, version: d.version })
        }}
      >
        <label className="flex flex-col gap-1 text-xs text-zinc-600 dark:text-zinc-400">
          My note
          <textarea
            rows={2}
            maxLength={280}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="rounded-md border border-zinc-300 px-2 py-1.5 text-[13px] text-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
          />
        </label>
        {dirty && (
          <button
            type="submit"
            className="h-7 self-start rounded-md bg-indigo-600 px-2.5 text-xs font-medium text-white"
          >
            Save note
          </button>
        )}
      </form>
      <div className="flex gap-1.5">
        <button
          type="button"
          aria-pressed={d.pinned}
          onClick={() => curate.mutate({ id: d.id, pinned: !d.pinned })}
          className={cn(
            'h-[30px] rounded-md border px-2.5 text-xs',
            d.pinned
              ? 'border-indigo-200 bg-indigo-50 font-medium text-indigo-800 dark:border-indigo-800 dark:bg-indigo-950 dark:text-indigo-200'
              : 'border-zinc-200 bg-white text-zinc-800 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200',
          )}
        >
          {d.pinned ? 'Pinned' : 'Pin'}
        </button>
        <button
          type="button"
          aria-pressed={d.hidden}
          onClick={() => curate.mutate({ id: d.id, hidden: !d.hidden })}
          className="h-[30px] rounded-md border border-zinc-200 bg-white px-2.5 text-xs text-zinc-800 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
        >
          {d.hidden ? 'Show in the presentation' : 'Hide from the presentation'}
        </button>
      </div>
      {curate.error && <p className="text-xs text-amber-700">{curate.error.message}</p>}
    </section>
  )
}
