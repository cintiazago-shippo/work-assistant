import { ChevronLeft, ChevronRight, GripVertical, RefreshCw, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { isMac } from '@/shared/lib/platform'
import { ApiError } from '@/shared/api/client'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import {
  type Choice,
  type Day,
  type DayChanges,
  type TodoItem,
  type TopItem,
  useChooseTodo,
  useCloseDay,
  useDay,
  useEditDay,
  useRefreshGitHub,
  useReopenDay,
} from './days'
import { clockTime, dayTitle, localToday, nextMonday, shiftDay } from './format'

const SAVE_AFTER_MS = 800
const MAX_REFLECTION = 4000

const sectionTitle = 'm-0 text-xs font-semibold tracking-wide text-zinc-500 uppercase'
const card = 'rounded-xl border border-zinc-200 p-4 dark:border-zinc-800'

/** Daily review (F6 PRF-FR-10..15, S4.2): `/performance/review/:date?`, today by default. */
export function DailyReview() {
  const { date = 'today' } = useParams()
  const day = useDay(date)

  if (day.isPending) return <p className="py-6 text-zinc-500">Loading the day…</p>
  if (day.isError)
    return (
      <p role="alert" className="py-6 text-red-600 dark:text-red-400">
        Could not load the day: {day.error.message}
      </p>
    )
  return <DayPage key={`${day.data.date}-${day.data.status}`} day={day.data} route={date} />
}

function DayPage({ day, route }: { day: Day; route: string }) {
  const navigate = useNavigate()
  const isToday = route === 'today' || day.date === localToday()
  const open = day.status === 'open'
  const autosave = useAutosave(day, route)
  const [draft, update] = useDraft(day)
  const fields = { draft, update, change: autosave.change, saved: autosave.saved, open }
  const go = (to: string) =>
    void navigate(to === localToday() ? '/performance/review' : `/performance/review/${to}`)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">{dayTitle(day.date)}</h2>
        <StatusBadge day={day} />
        <span className="ml-auto flex items-center gap-1">
          <Button
            variant="ghost"
            className="h-7 px-1.5"
            aria-label="Previous day"
            onClick={() => go(shiftDay(day.date, -1))}
          >
            <ChevronLeft className="size-4" aria-hidden />
          </Button>
          <Button className="h-7" disabled={isToday} onClick={() => go(localToday())}>
            Today
          </Button>
          <Button
            variant="ghost"
            className="h-7 px-1.5"
            aria-label="Next day"
            disabled={isToday}
            onClick={() => go(shiftDay(day.date, 1))}
          >
            <ChevronRight className="size-4" aria-hidden />
          </Button>
        </span>
      </div>

      {day.status === 'none' && (
        <p className="rounded-lg bg-zinc-50 px-3 py-2 text-[13px] text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
          The app has no review for this day; here is what the activity log and GitHub show.
        </p>
      )}
      {day.after_close && day.after_close.count > 0 && <AfterClose day={day} />}

      <div className="flex flex-wrap items-start gap-5">
        <div className="min-w-0 flex-[999_1_460px] space-y-4">
          <Stats day={day} />
          <WhatYouDid day={day} isToday={isToday} />
          {(open || day.summary.todos.unfinished.length > 0) && day.status !== 'none' && (
            <NotFinished day={day} route={route} open={open} />
          )}
          {day.status !== 'none' && <Reflections {...fields} />}
        </div>
        <div className="min-w-[300px] flex-[1_1_340px] space-y-4">
          <section
            aria-label="Day coach"
            className={cn(
              card,
              'border-indigo-200 bg-indigo-50/40 dark:border-indigo-900 dark:bg-indigo-950/20',
            )}
          >
            <h3 className={cn(sectionTitle, 'text-indigo-700 dark:text-indigo-300')}>
              Day coach · for tomorrow
            </h3>
            <p className="mt-2 text-[13px] text-zinc-600 dark:text-zinc-400">
              Suggestions from the day's data arrive in the next update.
            </p>
          </section>
          {day.status !== 'none' && <TopThree day={day} {...fields} />}
          {day.status !== 'none' && <CloseOrReopen day={day} route={route} />}
        </div>
      </div>
    </div>
  )
}

function StatusBadge({ day }: { day: Day }) {
  if (day.status === 'open')
    return (
      <span className="rounded-full bg-orange-50 px-2 py-0.5 text-xs font-medium text-orange-800 dark:bg-orange-950 dark:text-orange-300">
        Open · the day ends at {clockTime(day.end)}
      </span>
    )
  if (day.status === 'closed' && day.closed_at)
    return (
      <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs font-medium text-green-800 dark:bg-green-950 dark:text-green-300">
        Closed at {clockTime(day.closed_at)}
      </span>
    )
  if (day.status === 'skipped')
    return (
      <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
        Skipped
      </span>
    )
  return null
}

function Stats({ day }: { day: Day }) {
  const s = day.summary.stats
  const tiles = [
    {
      label: 'Todos',
      value: `${s.todos_done_of_planned} of ${s.todos_planned}`,
      note: `planned${s.todos_added ? ` · +${s.todos_added} added` : ''}`,
    },
    { label: 'Goals', value: `${s.goals_hit} of ${s.goals_total}`, note: 'day goals hit' },
    {
      label: 'PRs merged',
      value: s.prs_merged ?? '—',
      note: s.prs_merged === null ? 'GitHub unavailable' : `on GitHub · ${s.prs_opened} opened`,
    },
    {
      label: 'Reviews',
      value: s.reviews ?? '—',
      note: s.reviews === null ? 'GitHub unavailable' : 'submitted on GitHub',
    },
    {
      label: 'Agents',
      value: `${s.agent_runs} run${s.agent_runs === 1 ? '' : 's'}`,
      note: `$${s.agent_cost_usd.toFixed(2)}${s.agent_failed ? ` · ${s.agent_failed} failed` : ''}`,
    },
  ]
  return (
    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
      {tiles.map((t) => (
        <div
          key={t.label}
          className="rounded-lg border border-zinc-200 px-3 py-2.5 dark:border-zinc-800"
        >
          <div className="text-xs text-zinc-500">{t.label}</div>
          <div className="mt-0.5 text-xl font-semibold">{t.value}</div>
          <div className="text-xs text-zinc-500">{t.note}</div>
        </div>
      ))}
    </div>
  )
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <div className="w-[92px] shrink-0 text-[13px] text-zinc-500">{title}</div>
      <ul className="m-0 flex flex-1 list-none flex-col gap-1 p-0">{children}</ul>
    </div>
  )
}

function External({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="text-indigo-600 hover:underline dark:text-indigo-400"
    >
      {children}
    </a>
  )
}

const REVIEW_STATE: Record<string, string> = {
  APPROVED: 'approved',
  CHANGES_REQUESTED: 'changes requested',
  COMMENTED: 'commented',
}

function WhatYouDid({ day, isToday }: { day: Day; isToday: boolean }) {
  const { todos, goals, tasks, agents, github } = day.summary
  const refresh = useRefreshGitHub()
  const empty =
    tasks.length === 0 &&
    todos.done_total === 0 &&
    agents.runs === 0 &&
    goals.day.length === 0 &&
    github.merged.length + github.opened.length + github.reviews.length === 0
  const missed = goals.day.filter((g) => !g.achieved)
  return (
    <section aria-label="What you did" className={cn(card, 'space-y-3')}>
      <h3 className={sectionTitle}>What you did</h3>
      {empty && <p className="text-[13px] text-zinc-500">Nothing recorded yet for this day.</p>}
      {tasks.length > 0 && (
        <Group title="Tasks">
          {tasks.map((g) =>
            g.entries.map((e, i) => (
              <li key={`${g.task_id}-${i}`}>
                <Link to={`/tasks/${g.task_id}`} className="hover:underline">
                  {e.summary}
                </Link>
                {e.url && (
                  <>
                    {' '}
                    <External href={e.url}>link</External>
                  </>
                )}
              </li>
            )),
          )}
        </Group>
      )}
      {github.status === 'ok' &&
        github.merged.length + github.opened.length + github.reviews.length > 0 && (
          <Group title="GitHub">
            {github.merged.map((p) => (
              <li key={`m-${p.url}`}>
                Merged <External href={p.url}>{`${p.repo.split('/')[1]} #${p.number}`}</External>{' '}
                {p.title}
              </li>
            ))}
            {github.opened.map((p) => (
              <li key={`o-${p.url}`}>
                Opened <External href={p.url}>{`${p.repo.split('/')[1]} #${p.number}`}</External>{' '}
                {p.title}
              </li>
            ))}
            {github.reviews.map((r) => (
              <li key={`r-${r.url}`}>
                Reviewed <External href={r.url}>{`${r.repo.split('/')[1]} #${r.number}`}</External>{' '}
                by {r.author}: {r.states.map((s) => REVIEW_STATE[s] ?? s).join(', ')}
              </li>
            ))}
          </Group>
        )}
      {todos.done_total > 0 && (
        <Group title="Todos">
          <li>
            Closed {todos.done_total}
            {todos.added.length > 0 && ` · added ${todos.added.length} during the day`}
          </li>
        </Group>
      )}
      {(goals.day.length > 0 || goals.achieved_longer.length > 0) && (
        <Group title="Goals">
          {goals.day.length > 0 && (
            <li>
              Hit {goals.day.filter((g) => g.achieved).length} of {goals.day.length}
              {missed.length > 0 && `; missed ${missed.map((g) => `“${g.title}”`).join(', ')}`}
            </li>
          )}
          {goals.achieved_longer.map((g) => (
            <li key={g}>{g}</li>
          ))}
        </Group>
      )}
      {agents.runs > 0 && (
        <Group title="Agents">
          <li>
            {agents.runs} run{agents.runs === 1 ? '' : 's'} · ${agents.cost_usd.toFixed(2)}
          </li>
          {agents.failed.map((f) => (
            <li key={f.run_id} className="text-red-700 dark:text-red-400">
              {f.summary}
              {f.reason && `: ${f.reason}`}
            </li>
          ))}
        </Group>
      )}
      <div className="flex items-center gap-2 border-t border-zinc-100 pt-2 text-xs text-zinc-500 dark:border-zinc-800">
        {github.status === 'ok' ? (
          <span>
            GitHub read with your gh login
            {github.checked_at && ` · checked at ${clockTime(github.checked_at)}`}
          </span>
        ) : (
          <span role="status">GitHub: {github.reason}</span>
        )}
        {isToday && day.status === 'open' && (
          <Button
            variant="ghost"
            className="ml-auto h-6 px-1.5 text-xs"
            disabled={refresh.isPending}
            onClick={() => refresh.mutate(undefined)}
          >
            <RefreshCw className="size-3" aria-hidden />
            {github.status === 'ok' ? 'Refresh' : 'Try again'}
          </Button>
        )}
      </div>
    </section>
  )
}

const CHOICES: { kind: Choice['kind']; label: string }[] = [
  { kind: 'move_tomorrow', label: 'Move to tomorrow' },
  { kind: 'reschedule', label: 'Reschedule…' },
  { kind: 'drop', label: 'Drop' },
]

function choiceOf(day: Day, todo: TodoItem): Choice {
  return day.choices[todo.id] ?? { kind: 'move_tomorrow', due: null }
}

function NotFinished({ day, route, open }: { day: Day; route: string; open: boolean }) {
  const choose = useChooseTodo(route)
  const [picking, setPicking] = useState<string | null>(null)
  const items = day.summary.todos.unfinished
  const tomorrow = day.tomorrow ?? shiftDay(day.date, 1)
  const pick = (todo: TodoItem, choice: Choice) => {
    setPicking(null)
    choose.mutate({ todoId: todo.id, choice })
  }
  return (
    <section aria-label="Not finished" className={cn(card, 'space-y-2')}>
      <div className="flex items-baseline gap-2">
        <h3 className={cn(sectionTitle, 'flex-1')}>Not finished · {items.length}</h3>
        {open && <span className="text-xs text-zinc-500">applied when you close the day</span>}
      </div>
      {items.length === 0 && (
        <p className="text-[13px] text-zinc-500">Everything planned is done.</p>
      )}
      {choose.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {choose.error.message}
        </p>
      )}
      {items.map((todo) => {
        const current = choiceOf(day, todo)
        return (
          <div key={todo.id} className="border-t border-zinc-100 py-1.5 dark:border-zinc-800">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="min-w-0 flex-1">
                {todo.title}
                {todo.priority === 'high' && (
                  <span className="ml-1.5 rounded-full bg-orange-100 px-1.5 text-[11px] font-semibold text-orange-800 dark:bg-orange-950 dark:text-orange-300">
                    high
                  </span>
                )}
              </span>
              <div
                role="radiogroup"
                aria-label={`What happens to “${todo.title}”`}
                className="flex gap-1"
              >
                {CHOICES.map((c) => {
                  const on = current.kind === c.kind
                  return (
                    <button
                      key={c.kind}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      disabled={!open || choose.isPending}
                      onClick={() =>
                        c.kind === 'reschedule'
                          ? setPicking(picking === todo.id ? null : todo.id)
                          : pick(todo, { kind: c.kind, due: null })
                      }
                      className={cn(
                        'h-7 rounded-md border px-2 text-xs disabled:opacity-60',
                        on
                          ? 'border-indigo-600 bg-indigo-50 font-semibold text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200'
                          : 'border-zinc-200 text-zinc-700 dark:border-zinc-700 dark:text-zinc-300',
                      )}
                    >
                      {c.kind === 'reschedule' && on && current.due ? `To ${current.due}` : c.label}
                    </button>
                  )
                })}
              </div>
            </div>
            {picking === todo.id && (
              <div className="mt-1.5 flex flex-wrap items-center justify-end gap-2 text-xs">
                <Button
                  className="h-7 text-xs"
                  onClick={() => pick(todo, { kind: 'reschedule', due: nextMonday(tomorrow) })}
                >
                  Next Monday
                </Button>
                <label className="flex items-center gap-1.5 text-zinc-600 dark:text-zinc-400">
                  Pick a date
                  <input
                    type="date"
                    min={shiftDay(tomorrow, 1)}
                    className="h-7 rounded-md border border-zinc-200 px-1.5 dark:border-zinc-700 dark:bg-zinc-900"
                    onChange={(e) =>
                      e.target.value && pick(todo, { kind: 'reschedule', due: e.target.value })
                    }
                  />
                </label>
              </div>
            )}
          </div>
        )
      })}
    </section>
  )
}

type Draft = { went_well: string; blockers: string; energy: number | null; top3: TopItem[] }

/** Saves the fields I changed a moment after I stop typing (M4-D9). */
function useAutosave(day: Day, route: string) {
  const edit = useEditDay(route)
  const version = useRef(day.version)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const dirty = useRef<DayChanges>({})
  const [saved, setSaved] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')

  const flush = () => {
    const changes = dirty.current
    if (Object.keys(changes).length === 0) return
    dirty.current = {}
    setSaved('saving')
    edit.mutate(
      { changes, version: version.current },
      {
        onSuccess: (next) => {
          version.current = next.version
          setSaved('saved')
        },
        onError: (error) => {
          // Another window saved first: keep what I typed and send it again on top.
          if (error instanceof ApiError && error.problem.status === 412) {
            edit.mutate(
              { changes },
              {
                onSuccess: (next) => {
                  version.current = next.version
                  setSaved('saved')
                },
                onError: () => setSaved('error'),
              },
            )
            return
          }
          setSaved('error')
        },
      },
    )
  }

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current)
      flush()
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- save once on leaving
    [],
  )

  const change = (changes: DayChanges) => {
    dirty.current = { ...dirty.current, ...changes }
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(flush, SAVE_AFTER_MS)
  }
  return { change, saved }
}

function useDraft(day: Day): [Draft, (patch: Partial<Draft>) => void] {
  const [draft, setDraft] = useState<Draft>({
    went_well: day.went_well,
    blockers: day.blockers,
    energy: day.energy,
    top3: day.top3,
  })
  return [draft, (patch) => setDraft((d) => ({ ...d, ...patch }))]
}

type Fields = {
  draft: Draft
  update: (patch: Partial<Draft>) => void
  change: (changes: DayChanges) => void
  saved: 'idle' | 'saving' | 'saved' | 'error'
  open: boolean
}

function Reflections({ draft, update, change, saved, open }: Fields) {
  const field =
    'w-full resize-none rounded-lg border border-zinc-200 p-2 text-sm text-zinc-900 disabled:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100'
  return (
    <section aria-label="Reflections" className={cn(card, 'space-y-3')}>
      <div className="flex items-baseline gap-2">
        <h3 className={cn(sectionTitle, 'flex-1')}>Reflections</h3>
        <span role="status" className="text-xs text-zinc-500">
          {saved === 'saving'
            ? 'Saving…'
            : saved === 'saved'
              ? 'Saved'
              : saved === 'error'
                ? 'Not saved'
                : ''}
        </span>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {(
          [
            ['went_well', 'What went well'],
            ['blockers', 'Blockers and interruptions'],
          ] as const
        ).map(([key, label]) => (
          <label
            key={key}
            className="flex flex-col gap-1.5 text-[13px] text-zinc-600 dark:text-zinc-400"
          >
            {label}
            <textarea
              rows={3}
              maxLength={MAX_REFLECTION}
              disabled={!open}
              value={draft[key]}
              onChange={(e) => {
                update({ [key]: e.target.value })
                change({ [key]: e.target.value })
              }}
              className={field}
            />
          </label>
        ))}
      </div>
      <div
        role="group"
        aria-label="Energy"
        className="flex items-center gap-2 text-[13px] text-zinc-600 dark:text-zinc-400"
      >
        Energy
        {[1, 2, 3, 4, 5].map((n) => {
          const on = draft.energy === n
          return (
            <button
              key={n}
              type="button"
              aria-pressed={on}
              disabled={!open}
              onClick={() => {
                const energy = on ? null : n
                update({ energy })
                change({ energy })
              }}
              className={cn(
                'size-8 rounded-lg border',
                on
                  ? 'border-indigo-600 bg-indigo-50 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200'
                  : 'border-zinc-200 text-zinc-700 dark:border-zinc-700 dark:text-zinc-300',
              )}
            >
              {n}
            </button>
          )
        })}
        <span className="text-zinc-500">optional</span>
      </div>
    </section>
  )
}

function TopThree({ day, draft, update, change, open }: Fields & { day: Day }) {
  const [text, setText] = useState('')
  const listId = `top3-options-${day.date}`
  const options = day.summary.todos.unfinished.filter(
    (t) => !draft.top3.some((i) => i.todo_id === t.id),
  )
  const set = (top3: TopItem[]) => {
    update({ top3 })
    change({ top3 })
  }
  const add = () => {
    const title = text.trim()
    if (!title || draft.top3.length >= 3) return
    const todo = options.find((t) => t.title === title)
    set([...draft.top3, { title, todo_id: todo?.id ?? null }])
    setText('')
  }
  const move = (from: number, to: number) => {
    const next = [...draft.top3]
    const [item] = next.splice(from, 1)
    if (item) next.splice(to, 0, item)
    set(next)
  }
  return (
    <section aria-label="Tomorrow's top 3" className={cn(card, 'space-y-2')}>
      <h3 className={sectionTitle}>Tomorrow’s top 3</h3>
      <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
        {draft.top3.map((item, i) => (
          <li
            key={`${item.title}-${i}`}
            className="flex items-center gap-2 rounded-lg border border-zinc-100 px-2 py-1.5 dark:border-zinc-800"
          >
            <GripVertical className="size-3.5 text-zinc-400" aria-hidden />
            <span className="font-semibold text-indigo-700 dark:text-indigo-300">{i + 1}</span>
            <span className="min-w-0 flex-1">
              {item.title}
              {!item.todo_id && <span className="ml-1 text-xs text-zinc-500">· new todo</span>}
            </span>
            {open && (
              <>
                <Button
                  variant="ghost"
                  className="h-7 px-1.5 text-xs"
                  aria-label={`Move “${item.title}” up`}
                  disabled={i === 0}
                  onClick={() => move(i, i - 1)}
                >
                  ↑
                </Button>
                <Button
                  variant="ghost"
                  className="h-7 px-1.5"
                  aria-label={`Remove “${item.title}”`}
                  onClick={() => set(draft.top3.filter((_, j) => j !== i))}
                >
                  <X className="size-3.5" aria-hidden />
                </Button>
              </>
            )}
          </li>
        ))}
      </ol>
      {open && draft.top3.length < 3 && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            add()
          }}
        >
          <label className="sr-only" htmlFor={`${listId}-input`}>
            Add to tomorrow’s top 3
          </label>
          <input
            id={`${listId}-input`}
            list={listId}
            value={text}
            maxLength={200}
            onChange={(e) => setText(e.target.value)}
            placeholder="Pick from your todos or type one…"
            className="h-9 w-full rounded-lg border border-dashed border-zinc-300 bg-transparent px-2.5 text-[13px] dark:border-zinc-700"
          />
          <datalist id={listId}>
            {options.map((t) => (
              <option key={t.id} value={t.title} />
            ))}
          </datalist>
        </form>
      )}
      {draft.top3.length === 0 && !open && (
        <p className="text-[13px] text-zinc-500">None picked.</p>
      )}
    </section>
  )
}

function closingLine(day: Day): string {
  const counts = { move_tomorrow: 0, reschedule: 0, drop: 0 }
  for (const todo of day.summary.todos.unfinished) counts[choiceOf(day, todo).kind] += 1
  const parts = [
    counts.move_tomorrow &&
      `${counts.move_tomorrow} todo${counts.move_tomorrow === 1 ? '' : 's'} move to tomorrow`,
    counts.reschedule && `${counts.reschedule} rescheduled`,
    counts.drop && `${counts.drop} dropped`,
  ].filter(Boolean)
  return parts.length ? parts.join(' · ') : 'Nothing to move'
}

function CloseOrReopen({ day, route }: { day: Day; route: string }) {
  const close = useCloseDay(route)
  const reopen = useReopenDay(route)
  const [confirming, setConfirming] = useState(false)
  const shortcut = isMac() ? '⌘⇧E' : 'Ctrl+Shift+E'

  if (day.status === 'closed') {
    const a = day.applied
    return (
      <div className="space-y-2 text-[13px]">
        {a && (
          <p className="text-zinc-600 dark:text-zinc-400">
            Closing moved {a.moved_tomorrow} to tomorrow, rescheduled {a.rescheduled}, dropped{' '}
            {a.dropped}
            {a.top3_created > 0 &&
              `, added ${a.top3_created} new todo${a.top3_created === 1 ? '' : 's'}`}
            .
          </p>
        )}
        {day.can_reopen && (
          <Button
            className="w-full justify-center"
            disabled={reopen.isPending}
            onClick={() => reopen.mutate(undefined)}
          >
            Reopen the day
          </Button>
        )}
      </div>
    )
  }
  if (day.status !== 'open') return null

  const undecided = day.summary.todos.unfinished.filter((t) => !(t.id in day.choices))
  const doClose = () => {
    setConfirming(false)
    close.mutate()
  }
  return (
    <div className="space-y-1.5">
      <Button
        variant="primary"
        className="h-10 w-full justify-center bg-zinc-900 hover:bg-zinc-800 dark:bg-zinc-100 dark:text-zinc-900"
        disabled={close.isPending}
        onClick={() => (undecided.length ? setConfirming(true) : doClose())}
      >
        Close the day <span className="ml-1 text-xs opacity-60">{shortcut}</span>
      </Button>
      <p className="text-center text-xs text-zinc-500">
        {closingLine(day)} · you can reopen until tomorrow closes
      </p>
      {close.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          Could not close the day: {close.error.message}
        </p>
      )}
      {confirming && (
        <Dialog title="Close the day?" onClose={() => setConfirming(false)}>
          <p className="text-[13px] text-zinc-600 dark:text-zinc-400">
            {undecided.length} unfinished todo{undecided.length === 1 ? '' : 's'} will move to
            tomorrow.
          </p>
          <div className="mt-4 flex justify-end gap-2">
            <Button onClick={() => setConfirming(false)}>Choose first</Button>
            <Button variant="primary" autoFocus onClick={doClose}>
              Close the day
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  )
}

function AfterClose({ day }: { day: Day }) {
  const after = day.after_close
  if (!after) return null
  return (
    <section
      aria-label="After you closed"
      className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-[13px] dark:border-zinc-800 dark:bg-zinc-900"
    >
      <span className="font-medium">
        {after.count} more thing{after.count === 1 ? '' : 's'} after you closed:
      </span>{' '}
      {[
        after.todos_done.length &&
          `${after.todos_done.length} todo${after.todos_done.length === 1 ? '' : 's'} done`,
        after.merged.length &&
          `${after.merged.length} PR${after.merged.length === 1 ? '' : 's'} merged`,
        after.reviews.length &&
          `${after.reviews.length} review${after.reviews.length === 1 ? '' : 's'}`,
        after.runs && `${after.runs} agent run${after.runs === 1 ? '' : 's'}`,
      ]
        .filter(Boolean)
        .join(', ')}
    </section>
  )
}
