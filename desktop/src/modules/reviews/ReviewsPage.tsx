import { GitPullRequest, GripVertical, RefreshCw, RotateCcw } from 'lucide-react'
import { type KeyboardEvent, useId, useRef, useState } from 'react'
import { Link, Route, Routes, useLocation, useNavigate } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { DetailsPanel } from '@/shared/ui/DetailsPanel'
import { cn } from '@/shared/ui/cn'
import { Menu } from '@/shared/ui/Menu'
import { Tabs } from '@/shared/ui/Tabs'

import {
  type MoveTarget,
  type Queue,
  type ReviewItem,
  type SnoozeChoice,
  useMove,
  useQueue,
  useRefresh,
  useSnooze,
  useSnoozed,
  useUnmove,
  useUnsnooze,
} from './api'
import { ago, CI, clock, isUrgent, requestedFrom, size, waiting, wakes } from './format'
import { AiCell, AiPanel } from './AiReview'
import { ReviewNextButton } from './ReviewNextButton'
import { ReviewWorkspace } from './ReviewWorkspace'

type Filter = 'all' | 'me' | 'teams'
const FILTERS: Record<Filter, (i: ReviewItem) => boolean> = {
  all: () => true,
  me: (i) => i.to_me,
  teams: (i) => !i.to_me,
}

/**
 * Reviews (F4, S5.2): the PRs waiting on my review in score order (REV-FR-01, 02). Keys:
 * j / k row, Enter open, s snooze, ⌥↑ / ⌥↓ move.
 */
export function ReviewsPage() {
  return (
    <Routes>
      <Route index element={<QueuePage />} />
      <Route path=":itemId" element={<ReviewWorkspace />} />
    </Routes>
  )
}

interface PostedState {
  posted?: { url: string; posted: number; kept: number; failed: string[]; pr: string }
}

/** After *Post review* (S5.5): what was posted, a link to it, and any file comment that
 * didn't go (it stayed a draft). */
function PostedBanner() {
  const location = useLocation()
  const navigate = useNavigate()
  const posted = (location.state as PostedState | null)?.posted
  if (!posted) return null
  return (
    <div
      role="status"
      className="flex flex-wrap items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[13px] dark:border-emerald-900 dark:bg-emerald-950/40"
    >
      <div className="min-w-0 flex-1 space-y-1">
        <p>
          Review posted on <span className="font-mono">{posted.pr}</span> with {posted.posted}{' '}
          {posted.posted === 1 ? 'comment' : 'comments'}.{' '}
          <a href={posted.url} target="_blank" rel="noreferrer" className="underline">
            View on GitHub
          </a>
          {posted.kept > 0 &&
            ` · ${posted.kept} ${posted.kept === 1 ? 'draft stays' : 'drafts stay'} for later`}
        </p>
        {posted.failed.map((f) => (
          <p key={f} className="text-red-700 dark:text-red-400">
            Didn't post a file comment ({f}); it stays a draft.
          </p>
        ))}
      </div>
      <button
        type="button"
        onClick={() => void navigate('.', { replace: true, state: null })}
        className="text-xs text-zinc-600 hover:underline dark:text-zinc-400"
      >
        Dismiss
      </button>
    </div>
  )
}

function QueuePage() {
  const queue = useQueue()
  const refresh = useRefresh()
  const [filter, setFilter] = useState<Filter>('all')
  const [showSnoozed, setShowSnoozed] = useState(false)
  const [aiFor, setAiFor] = useState<string | null>(null)

  const data = queue.data
  const aiItem = data ? [...data.items, ...data.drafts].find((i) => i.id === aiFor) : undefined
  const count = (f: Filter) => (data ? data.items.filter(FILTERS[f]).length : 0)

  return (
    <div className="mx-auto max-w-6xl space-y-4 py-6">
      <header className="flex flex-wrap items-center gap-3">
        <div className="flex-1" />
        {data?.synced_at && (
          <span className="text-xs text-zinc-500">Synced from GitHub {ago(data.synced_at)}</span>
        )}
        <Button onClick={() => refresh.mutate()} disabled={refresh.isPending}>
          <RefreshCw className={cn('size-3.5', refresh.isPending && 'animate-spin')} aria-hidden />
          {refresh.isPending ? 'Refreshing…' : 'Refresh'}
        </Button>
        <ReviewNextButton />
      </header>
      <PostedBanner />
      <div className="flex flex-col gap-4">
        {queue.isPending && <p className="text-zinc-500">Loading your review queue…</p>}
        {queue.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            Couldn't load the review queue: {String(queue.error)}
          </p>
        )}
        {refresh.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            Couldn't refresh: {String(refresh.error)}
          </p>
        )}
        {data && <SyncProblem queue={data} />}
        {aiItem && (
          <DetailsPanel>
            <AiPanel item={aiItem} onClose={() => setAiFor(null)} />
          </DetailsPanel>
        )}
        {data && (
          <Tabs<Filter>
            label="Requested from"
            value={filter}
            onChange={setFilter}
            tabs={[
              { id: 'all', label: 'All', badge: count('all') },
              { id: 'me', label: 'Me', badge: count('me') },
              { id: 'teams', label: 'My teams', badge: count('teams') },
            ]}
          >
            <div className="flex flex-col gap-3">
              <div className="flex items-center gap-3 text-[13px] text-zinc-600 dark:text-zinc-400">
                <span>
                  Sorted by priority: hover or focus a score to see why. Drag a row or press{' '}
                  <kbd className={KBD}>⌥↑</kbd> <kbd className={KBD}>⌥↓</kbd> to move it.
                </span>
                <div className="flex-1" />
                {data.snoozed > 0 && (
                  <button
                    type="button"
                    aria-expanded={showSnoozed}
                    onClick={() => setShowSnoozed(!showSnoozed)}
                    className="rounded px-1 font-medium hover:underline"
                  >
                    Snoozed · {data.snoozed}
                  </button>
                )}
              </div>
              {showSnoozed && data.snoozed > 0 && <SnoozedList />}
              <QueueTable
                label="Waiting on your review"
                items={data.items.filter(FILTERS[filter])}
                onOpenAi={setAiFor}
                empty={
                  data.items.length === 0
                    ? 'Nothing is waiting on your review.'
                    : 'Nothing in this list.'
                }
              />
              {data.drafts.filter(FILTERS[filter]).length > 0 && (
                <>
                  <h2 className="mt-2 text-xs font-semibold text-zinc-600 dark:text-zinc-400">
                    Drafts · {data.drafts.filter(FILTERS[filter]).length}
                  </h2>
                  <QueueTable
                    label="Draft PRs"
                    items={data.drafts.filter(FILTERS[filter])}
                    onOpenAi={setAiFor}
                  />
                </>
              )}
              <p className="text-xs text-zinc-500">
                A PR leaves the queue when the request is gone (you reviewed it, it was removed, or
                it merged or closed); a new request brings it back.
              </p>
            </div>
          </Tabs>
        )}
      </div>
    </div>
  )
}

function SyncProblem({ queue }: { queue: Queue }) {
  const error = queue.sync.error
  if (!error) return null
  const limited = queue.sync.reset_at
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[13px] text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200"
    >
      <span>
        {limited
          ? `GitHub is rate limiting until ${clock(limited)}. `
          : `Couldn't read GitHub: ${error}. `}
        {queue.synced_at ? 'Showing the queue from the last sync.' : ''}
      </span>
      {!limited && (
        <Link to="/settings" className="font-medium underline">
          Open Settings
        </Link>
      )}
    </div>
  )
}

function SnoozedList() {
  const snoozed = useSnoozed(true)
  const unsnooze = useUnsnooze()
  return (
    <ul
      aria-label="Snoozed reviews"
      className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800"
    >
      {(snoozed.data?.items ?? []).map((item) => (
        <li key={item.id} className="flex items-center gap-3 px-3 py-2 text-[13px]">
          <a
            href={item.url}
            target="_blank"
            rel="noreferrer"
            className="font-medium hover:underline"
          >
            {item.title}
          </a>
          <span className="text-zinc-500">
            {item.repo} · {wakes(item)}
          </span>
          <div className="flex-1" />
          <Button variant="ghost" onClick={() => unsnooze.mutate(item.id)}>
            Unsnooze
          </Button>
        </li>
      ))}
    </ul>
  )
}

const KBD =
  'rounded border border-zinc-300 px-1 font-sans text-[11px] text-zinc-500 dark:border-zinc-700 dark:text-zinc-400'
const TH = 'px-2 py-2 text-left text-xs font-semibold text-zinc-600 dark:text-zinc-400'
const TD = 'px-2 py-2 align-top'

function QueueTable({
  label,
  items,
  empty,
  onOpenAi,
}: {
  label: string
  items: ReviewItem[]
  empty?: string
  onOpenAi: (id: string) => void
}) {
  const move = useMove()
  const navigate = useNavigate()
  const rows = useRef<(HTMLTableRowElement | null)[]>([])
  const [active, setActive] = useState(0)
  const [snoozeOpen, setSnoozeOpen] = useState<string | null>(null)
  const [dragged, setDragged] = useState<string | null>(null)

  if (items.length === 0) {
    return empty ? (
      <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-zinc-300 py-10 text-zinc-500 dark:border-zinc-700">
        <GitPullRequest className="size-5" aria-hidden />
        <p>{empty}</p>
      </div>
    ) : null
  }

  const focus = (n: number) => {
    const at = Math.max(0, Math.min(items.length - 1, n))
    setActive(at)
    rows.current[at]?.focus()
  }
  const moveTo = (item: ReviewItem, target: MoveTarget) => move.mutate({ id: item.id, target })

  const onKeyDown = (event: KeyboardEvent<HTMLTableRowElement>, n: number) => {
    const item = items[n]
    if (!item || event.target !== event.currentTarget) return
    if (event.altKey && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) {
      event.preventDefault()
      const up = event.key === 'ArrowUp'
      const neighbour = items[up ? n - 1 : n + 1]
      if (neighbour) {
        moveTo(item, up ? { before_id: neighbour.id } : { after_id: neighbour.id })
        setActive(up ? n - 1 : n + 1)
      }
    } else if (event.key === 'j' || event.key === 'ArrowDown') {
      event.preventDefault()
      focus(n + 1)
    } else if (event.key === 'k' || event.key === 'ArrowUp') {
      event.preventDefault()
      focus(n - 1)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      void navigate(`/reviews/${item.id}`)
    } else if (event.key === 's') {
      event.preventDefault()
      setSnoozeOpen(item.id)
    }
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
      <table
        aria-label={label}
        className="w-full min-w-[660px] table-fixed border-collapse text-[13px]"
      >
        <thead className="bg-zinc-50 dark:bg-zinc-900">
          <tr>
            <th scope="col" className={cn(TH, 'w-16')}>
              Score
            </th>
            <th scope="col" className={TH}>
              Pull request
            </th>
            <th scope="col" className={cn(TH, 'w-28')}>
              Requested
            </th>
            <th scope="col" className={cn(TH, 'w-16')}>
              Waiting
            </th>
            <th scope="col" className={cn(TH, 'w-20')}>
              CI
            </th>
            <th scope="col" className={cn(TH, 'w-32')}>
              AI review
            </th>
            <th scope="col" className={cn(TH, 'w-20')}>
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
          {items.map((item, n) => (
            <tr
              key={item.id}
              ref={(el) => {
                rows.current[n] = el
              }}
              tabIndex={n === active ? 0 : -1}
              aria-label={item.title}
              onFocus={() => setActive(n)}
              onKeyDown={(e) => onKeyDown(e, n)}
              draggable
              onDragStart={(e) => {
                setDragged(item.id)
                e.dataTransfer.effectAllowed = 'move'
                e.dataTransfer.setData('text/plain', item.id)
              }}
              onDragEnd={() => setDragged(null)}
              onDragOver={(e) => {
                if (dragged && dragged !== item.id) e.preventDefault()
              }}
              onDrop={(e) => {
                e.preventDefault()
                const source = items.find((i) => i.id === dragged)
                setDragged(null)
                if (!source || source.id === item.id) return
                const box = e.currentTarget.getBoundingClientRect()
                const above = e.clientY < box.top + box.height / 2
                moveTo(source, above ? { before_id: item.id } : { after_id: item.id })
              }}
              className={cn(
                'outline-none focus-visible:bg-indigo-50/60 dark:focus-visible:bg-indigo-950/30',
                dragged === item.id && 'opacity-50',
              )}
            >
              <td className={TD}>
                <div className="flex items-center gap-1.5">
                  <GripVertical className="size-3.5 cursor-grab text-zinc-400" aria-hidden />
                  <ScoreCell item={item} />
                </div>
              </td>
              <th scope="row" className={cn(TD, 'text-left font-medium break-words')}>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Link to={`/reviews/${item.id}`} className="hover:underline">
                    {item.title}
                  </Link>
                  {isUrgent(item) && (
                    <span className="rounded bg-red-100 px-1.5 text-[11px] font-semibold text-red-800 dark:bg-red-950 dark:text-red-300">
                      urgent
                    </span>
                  )}
                  {item.draft && (
                    <span className="rounded border border-zinc-200 px-1.5 text-[11px] text-zinc-600 dark:border-zinc-700">
                      Draft
                    </span>
                  )}
                </div>
                <div className="text-xs font-normal text-zinc-500">
                  <span className="font-mono">{item.repo}</span> #{item.number} ·{' '}
                  <span className="font-mono whitespace-nowrap">{size(item)}</span>
                  {item.stacked > 0 && ` · ${item.stacked} stacked on it`}
                  {item.drafts > 0 &&
                    ` · ${item.drafts} draft ${item.drafts === 1 ? 'comment' : 'comments'}`}
                </div>
              </th>
              <td className={TD}>
                <div className="truncate">{item.author}</div>
                <div
                  title={requestedFrom(item)}
                  className={cn(
                    'truncate text-xs',
                    item.to_me
                      ? 'font-medium text-indigo-700 dark:text-indigo-300'
                      : 'text-zinc-500',
                  )}
                >
                  {requestedFrom(item)}
                </div>
              </td>
              <td className={TD}>{waiting(item.waiting_hours)}</td>
              <td className={TD}>
                <span
                  className={cn(
                    'rounded-full px-2 py-0.5 text-[11px] font-semibold',
                    CI[item.ci]?.className,
                  )}
                >
                  {CI[item.ci]?.label ?? item.ci}
                </span>
              </td>
              <td className={TD}>
                <AiCell item={item} onOpen={() => onOpenAi(item.id)} />
              </td>
              <td className={cn(TD, 'whitespace-nowrap')}>
                <RowActions
                  item={item}
                  snoozeOpen={snoozeOpen === item.id}
                  onSnoozeOpen={(o) => setSnoozeOpen(o ? item.id : null)}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ScoreCell({ item }: { item: ReviewItem }) {
  const [shown, setShown] = useState(false)
  const id = useId()
  return (
    <span className="relative">
      <button
        type="button"
        aria-describedby={id}
        onMouseEnter={() => setShown(true)}
        onMouseLeave={() => setShown(false)}
        onFocus={() => setShown(true)}
        onBlur={() => setShown(false)}
        className="border-b border-dashed border-zinc-400 font-semibold text-zinc-700 dark:text-zinc-200"
      >
        {item.score}
        {item.moved && <span className="sr-only"> (moved by you)</span>}
      </button>
      <span
        id={id}
        role="tooltip"
        className={cn(
          'absolute top-full left-0 z-20 mt-1 w-72 rounded-lg bg-zinc-900 px-3 py-2 text-xs leading-relaxed text-zinc-50 shadow-lg',
          !shown && 'sr-only',
        )}
      >
        <span className="mb-1 block font-semibold">Score {item.score}</span>
        {item.reasons.map((r) => (
          <span key={r.label} className="flex justify-between gap-4">
            <span>{r.label}</span>
            <span>
              {r.points > 0 ? '+' : r.points < 0 ? '\u2212' : ''}
              {Math.abs(r.points)}
            </span>
          </span>
        ))}
        {item.moved && <span className="mt-1 block text-zinc-300">Moved by you</span>}
      </span>
    </span>
  )
}

function inOneHour(): string {
  return new Date(Date.now() + 60 * 60 * 1000).toISOString()
}

function RowActions({
  item,
  snoozeOpen,
  onSnoozeOpen,
}: {
  item: ReviewItem
  snoozeOpen: boolean
  onSnoozeOpen: (open: boolean) => void
}) {
  const snooze = useSnooze()
  const unmove = useUnmove()
  const pick = (choice: SnoozeChoice) => snooze.mutate({ id: item.id, choice })
  return (
    <div className="flex items-center gap-1">
      {item.moved && (
        <button
          type="button"
          aria-label={`Back to score order: ${item.title}`}
          title="Back to score order"
          onClick={() => unmove.mutate(item.id)}
          className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <RotateCcw className="size-3.5" aria-hidden />
        </button>
      )}
      <Menu
        label={`Snooze ${item.title}`}
        align="end"
        open={snoozeOpen}
        onOpenChange={onSnoozeOpen}
        trigger={
          <span className="rounded px-2 py-1 text-xs text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800">
            Snooze
          </span>
        }
        items={[
          { id: 'hour', label: 'For 1 hour', onSelect: () => pick({ until: inOneHour() }) },
          {
            id: 'tomorrow',
            label: 'Until tomorrow',
            onSelect: () => pick({ until_tomorrow: true }),
          },
          {
            id: 'commits',
            label: 'Until new commits',
            onSelect: () => pick({ until_new_commits: true }),
          },
        ]}
      />
    </div>
  )
}
