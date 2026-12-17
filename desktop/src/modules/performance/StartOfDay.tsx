import { Check } from 'lucide-react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import { clockTime, dayTitle } from './format'
import { DEFAULT_REMINDER, describeReminder, type ReminderChoice } from './reminder'
import { ReminderFields } from './ReminderFields'
import {
  type OverdueTodo,
  planLimit,
  type StartPanel,
  useSkipDay,
  useSkipStart,
  useStartDay,
  useStartOfDay,
  useStartPanel,
} from './start'

const REVIEW = '/performance/review'

function greeting(now: Date = new Date()): string {
  const hour = now.getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  return 'Good evening'
}

/** "from yesterday", "due Monday", "due Dec 3". */
function overdueWhen(todo: OverdueTodo): string {
  const label = todo.ticked
    ? 'from yesterday'
    : `due ${new Date(`${todo.due_date}T12:00`).toLocaleDateString('en-US', { weekday: 'long' })}`
  return todo.priority === 'high' || todo.priority === 'urgent'
    ? `${label} · ${todo.priority}`
    : label
}

/**
 * The start of the day (DSH-FR-07, M4-D2, D11): shows on launch and when I come back after
 * the day boundary (04:00), until I start or skip the day. Mounted on every page.
 */
export function StartOfDay() {
  const panel = useStartPanel()
  const { open, waitingOn, show } = useStartOfDay()
  const location = useLocation()
  const boundary = useRef<number | null>(null)
  const refetch = panel.refetch

  // On launch: show it if the day hasn't been started or skipped.
  const shownOnce = useRef(false)
  useEffect(() => {
    if (!panel.data || shownOnce.current) return
    shownOnce.current = true
    if (panel.data.due) show()
  }, [panel.data, show])

  // When I come back after 04:00: the first focus, click or key after the boundary.
  useEffect(() => {
    if (panel.data) boundary.current = Date.parse(panel.data.next_boundary)
  }, [panel.data])
  useEffect(() => {
    const check = () => {
      if (boundary.current === null || Date.now() < boundary.current) return
      boundary.current = null
      void refetch().then(({ data }) => data?.due && show())
    }
    window.addEventListener('focus', check)
    window.addEventListener('keydown', check, true)
    window.addEventListener('pointerdown', check, true)
    return () => {
      window.removeEventListener('focus', check)
      window.removeEventListener('keydown', check, true)
      window.removeEventListener('pointerdown', check, true)
    }
  }, [refetch, show])

  // Back from the page I went to (an earlier day's review, Todos): offer it again.
  const arrived = useRef(false)
  useEffect(() => {
    if (!waitingOn) {
      arrived.current = false
      return
    }
    if (location.pathname.startsWith(waitingOn)) {
      arrived.current = true
      return
    }
    if (!arrived.current) return // still on the way there
    arrived.current = false
    void refetch().then(({ data }) => (data?.due ? show() : useStartOfDay.getState().hide()))
  }, [waitingOn, location.pathname, refetch, show])

  // Opened by the dashboard's *Start day*: look again first.
  useEffect(() => {
    if (open) void refetch()
  }, [open, refetch])

  if (!open || !panel.data) return null
  return <Panel key={panel.data.date} panel={panel.data} />
}

function Panel({ panel }: { panel: StartPanel }) {
  const hide = useStartOfDay((s) => s.hide)
  const skip = useSkipStart()
  const skipFor = () => skip.mutate(undefined, { onSuccess: () => hide() })
  const yesterday = panel.yesterday
  const subtitle = [
    dayTitle(panel.date),
    yesterday?.closed_at && `yesterday closed at ${clockTime(yesterday.closed_at)}`,
    yesterday?.energy != null && `energy ${yesterday.energy}`,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <Dialog
      title="Start of day"
      onClose={skipFor}
      className="flex max-h-[84vh] max-w-3xl flex-col"
      header={(titleId) => (
        <div className="flex items-start justify-between px-6 pt-5 pb-3">
          <div>
            <h2 id={titleId} className="text-xl font-semibold">
              {greeting()}
            </h2>
            <p className="text-[13px] text-zinc-500">{subtitle}</p>
          </div>
          <Button variant="ghost" onClick={skipFor} disabled={skip.isPending}>
            Skip for today
          </Button>
        </div>
      )}
    >
      {panel.unclosed ? <Unclosed unclosed={panel.unclosed} /> : <Plan panel={panel} />}
    </Dialog>
  )
}

/** An earlier day that wasn't closed: close it now or skip it (M4-D8). */
function Unclosed({ unclosed }: { unclosed: NonNullable<StartPanel['unclosed']> }) {
  const hide = useStartOfDay((s) => s.hide)
  const navigate = useNavigate()
  const skipDay = useSkipDay()
  const s = unclosed.stats
  const weekday = new Date(`${unclosed.date}T12:00`).toLocaleDateString('en-US', {
    weekday: 'long',
  })
  const facts = [
    `${s.todos_done_of_planned} of ${s.todos_planned} todos done`,
    s.prs_merged != null && `${s.prs_merged} PR${s.prs_merged === 1 ? '' : 's'} merged`,
    s.reviews != null && `${s.reviews} review${s.reviews === 1 ? '' : 's'}`,
    `${s.agent_runs} agent run${s.agent_runs === 1 ? '' : 's'}`,
  ]
    .filter(Boolean)
    .join(' · ')
  return (
    <div className="space-y-3 px-6 pb-6">
      <section
        aria-label={`${weekday} wasn't closed`}
        className="rounded-lg border border-amber-200 bg-amber-50 p-4 dark:border-amber-900 dark:bg-amber-950/40"
      >
        <h3 className="font-semibold">{weekday} wasn&apos;t closed</h3>
        <p className="mt-1 text-[13px] text-zinc-600 dark:text-zinc-300">
          {facts}. Close it now to get tomorrow&apos;s suggestions and decide what happens to the
          todos left. Reflections are optional.
        </p>
        <div className="mt-3 flex gap-2">
          <Button
            variant="primary"
            onClick={() => {
              hide(REVIEW)
              void navigate(`${REVIEW}/${unclosed.date}`)
            }}
          >
            Close {weekday} now
          </Button>
          <Button onClick={() => skipDay.mutate(unclosed.date)} disabled={skipDay.isPending}>
            Skip it
          </Button>
        </div>
        <p className="mt-2 text-xs text-zinc-500">
          Skipped days show as “Skipped” in History. Older unclosed days are skipped by themselves.
        </p>
      </section>
      <p className="text-[13px] text-zinc-500">
        After that: overdue todos, today&apos;s todos and goals, as on a normal morning.
      </p>
    </div>
  )
}

function Plan({ panel }: { panel: StartPanel }) {
  const hide = useStartOfDay((s) => s.hide)
  const start = useStartDay()
  const [ticked, setTicked] = useState<Set<string>>(
    () => new Set(panel.overdue.filter((o) => o.ticked).map((o) => o.id)),
  )
  const [removed, setRemoved] = useState<Set<string>>(() => new Set())
  const [added, setAdded] = useState<{ title: string; target: number | null }[]>([])
  const asking = !panel.reminder_asked // M4-D16: until Start the day saves an answer
  const [reminder, setReminder] = useState<Required<ReminderChoice>>(DEFAULT_REMINDER)
  const reminderUsable = !reminder.enabled || reminder.weekdays.length > 0
  const toggle = (set: Set<string>, id: string) => {
    const next = new Set(set)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  }

  const kept = panel.goals.filter((g) => !removed.has(g.id))
  const goalCount = kept.length + added.length
  const todoCount = panel.today_count + ticked.size
  const limit = planLimit([...kept.map((g) => g.title), ...added.map((g) => g.title)])
  const yesterday = panel.yesterday

  const begin = () =>
    start.mutate(
      {
        move: [...ticked],
        remove_goals: [...removed],
        add_goals: added.map((g) => ({ title: g.title, target: g.target })),
        reminder: asking ? reminder : null,
      },
      { onSuccess: () => hide() },
    )

  return (
    <>
      <div className="space-y-5 overflow-y-auto px-6 pb-5">
        {yesterday && (yesterday.top3.length > 0 || yesterday.added.length > 0) && (
          <div className="grid gap-3 sm:grid-cols-2">
            <section
              aria-label="Your top 3 for today"
              className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800"
            >
              <h3 className="text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
                Your top 3 for today
              </h3>
              {yesterday.top3.length > 0 ? (
                <ol className="mt-1 list-inside list-decimal text-[13px]">
                  {yesterday.top3.map((t) => (
                    <li key={t.title} className={cn(t.done && 'text-zinc-400 line-through')}>
                      {t.title}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="mt-1 text-[13px] text-zinc-500">You didn&apos;t pick a top 3.</p>
              )}
            </section>
            <section
              aria-label="Suggestions you added"
              className="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3 dark:border-indigo-900 dark:bg-indigo-950/30"
            >
              <h3 className="text-[11px] font-semibold tracking-wide text-indigo-700 uppercase dark:text-indigo-300">
                Suggestions you added
              </h3>
              <ul className="mt-1 space-y-0.5 text-[13px]">
                {yesterday.added.map((s) => (
                  <li key={s.title}>
                    <span className="font-medium">{s.title}</span>
                    {s.made && <span className="text-zinc-500"> · {s.made}</span>}
                  </li>
                ))}
                {yesterday.added.length === 0 && <li className="text-zinc-500">None yesterday.</li>}
              </ul>
              <Link
                to={`${REVIEW}/${yesterday.date}`}
                onClick={() => hide(REVIEW)}
                className="mt-1 inline-block text-xs text-zinc-600 hover:underline dark:text-zinc-400"
              >
                Open yesterday&apos;s review
              </Link>
            </section>
          </div>
        )}

        {panel.overdue.length > 0 && (
          <section aria-label="Overdue">
            <div className="flex items-baseline justify-between">
              <h3 className="text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
                Overdue · move to today?
              </h3>
              <button
                type="button"
                onClick={() => setTicked(new Set())}
                className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
              >
                Untick all
              </button>
            </div>
            <ul className="mt-1 divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
              {panel.overdue.map((o) => (
                <li key={o.id}>
                  <label className="flex cursor-pointer items-center gap-3 px-3 py-2 text-[13px]">
                    <input
                      type="checkbox"
                      checked={ticked.has(o.id)}
                      onChange={() => setTicked((s) => toggle(s, o.id))}
                      className="size-4 accent-indigo-600"
                    />
                    <span className="min-w-0 flex-1 truncate">{o.title}</span>
                    <span className="shrink-0 text-xs text-zinc-500">{overdueWhen(o)}</span>
                  </label>
                </li>
              ))}
            </ul>
          </section>
        )}

        <div className="grid gap-5 sm:grid-cols-2">
          <section aria-label="Today's todos">
            <h3 className="text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
              Today&apos;s todos · {todoCount}
            </h3>
            {limit !== null && todoCount > limit && (
              <p
                role="status"
                className="mt-1 rounded-md bg-amber-50 px-2 py-1.5 text-[13px] text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
              >
                {todoCount} planned, and your goal says at most {limit}.{' '}
                <Link to="/todos" onClick={() => hide('/todos')} className="underline">
                  Move one to tomorrow
                </Link>
              </p>
            )}
            {sourcesLine(panel.sources, ticked.size) && (
              <p className="mt-1 text-[13px] text-zinc-600 dark:text-zinc-300">
                {sourcesLine(panel.sources, ticked.size)}
              </p>
            )}
            <p className="mt-1 text-xs text-zinc-500">
              This list is what “planned” counts at the end of the day; todos you add later count as
              added.
            </p>
          </section>
          <section aria-label="Today's goals">
            <h3 className="text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
              Today&apos;s goals
            </h3>
            <ul className="mt-1 space-y-1 text-[13px]">
              {panel.goals.map((g) => (
                <li key={g.id}>
                  <label className="flex cursor-pointer items-center gap-2">
                    <input
                      type="checkbox"
                      checked={!removed.has(g.id)}
                      onChange={() => setRemoved((s) => toggle(s, g.id))}
                      className="size-4 accent-indigo-600"
                    />
                    <span
                      className={cn('flex-1', removed.has(g.id) && 'text-zinc-400 line-through')}
                    >
                      {g.title}
                    </span>
                    {g.target != null && (
                      <span className="text-xs text-zinc-500">target {g.target}</span>
                    )}
                  </label>
                </li>
              ))}
              {added.map((g, i) => (
                <li key={`new-${i}`} className="flex items-center gap-2">
                  <Check className="size-4 text-indigo-600" aria-hidden />
                  <span className="flex-1">{g.title}</span>
                  <button
                    type="button"
                    aria-label={`Remove ${g.title}`}
                    onClick={() => setAdded((list) => list.filter((_, j) => j !== i))}
                    className="text-xs text-zinc-500 hover:underline"
                  >
                    Remove
                  </button>
                </li>
              ))}
              {panel.goals.length === 0 && added.length === 0 && (
                <li className="text-zinc-500">No goals for today.</li>
              )}
            </ul>
            <AddGoal onAdd={(g) => setAdded((list) => [...list, g])} />
          </section>
        </div>

        {asking && (
          <section
            aria-label="Remind me to close the day"
            className="space-y-2 rounded-lg border border-dashed border-indigo-200 p-3 dark:border-indigo-900"
          >
            <div className="flex items-baseline gap-2">
              <h3 className="flex-1 text-[11px] font-semibold tracking-wide text-indigo-700 uppercase dark:text-indigo-300">
                Remind me to close the day
              </h3>
              <span className="text-xs text-zinc-500">
                asked once · Settings → Performance later
              </span>
            </div>
            <ReminderFields value={reminder} onChange={setReminder} />
          </section>
        )}
      </div>
      <div className="flex items-center justify-between gap-3 border-t border-zinc-100 px-6 py-3 dark:border-zinc-900">
        <p className="text-xs text-zinc-500">
          {reminderUsable
            ? footerLine(
                ticked.size,
                goalCount,
                asking && reminder.enabled
                  ? describeReminder(reminder.at, reminder.weekdays)
                  : null,
              )
            : 'Pick a day for the reminder, or choose No reminder'}
        </p>
        <Button
          variant="primary"
          data-autofocus
          onClick={begin}
          disabled={start.isPending || !reminderUsable}
        >
          Start the day
        </Button>
      </div>
      {start.isError && (
        <p role="alert" className="px-6 pb-3 text-xs text-red-600">
          Couldn&apos;t start the day: {start.error.message}
        </p>
      )}
    </>
  )
}

/** "3 from your top 3 · 2 moved from yesterday · 1 suggestion · 1 due today". */
export function sourcesLine(sources: StartPanel['sources'], moved: number): string {
  const carried = sources.carried + moved
  return [
    sources.top3 > 0 && `${sources.top3} from your top 3`,
    carried > 0 && `${carried} moved from yesterday`,
    sources.suggestions > 0 &&
      `${sources.suggestions} suggestion${sources.suggestions === 1 ? '' : 's'}`,
    sources.due_today > 0 && `${sources.due_today} due today`,
  ]
    .filter(Boolean)
    .join(' · ')
}

/** "Moves 2 todos to today and confirms 3 goals". */
export function footerLine(moves: number, goals: number, reminder: string | null = null): string {
  const parts = [
    moves > 0 && `moves ${moves} todo${moves === 1 ? '' : 's'} to today`,
    goals > 0 && `confirms ${goals} goal${goals === 1 ? '' : 's'}`,
    reminder && `reminds you at ${reminder}`,
  ].filter(Boolean)
  const line = parts.length > 0 ? parts.join(' and ') : 'keeps today as it is'
  return line.charAt(0).toUpperCase() + line.slice(1)
}

function AddGoal({ onAdd }: { onAdd: (goal: { title: string; target: number | null }) => void }) {
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [target, setTarget] = useState('')
  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="mt-1 text-[13px] text-indigo-600 hover:underline dark:text-indigo-400"
      >
        + Add a goal
      </button>
    )
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    const n = Number.parseInt(target, 10)
    onAdd({ title: title.trim(), target: Number.isFinite(n) && n > 0 ? n : null })
    setTitle('')
    setTarget('')
    setOpen(false)
  }
  return (
    <form onSubmit={submit} className="mt-2 flex items-center gap-2">
      <input
        aria-label="New goal for today"
        autoFocus
        value={title}
        maxLength={200}
        onChange={(e) => setTitle(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Escape') return
          e.stopPropagation() // Esc closes this field, not the panel (Esc = skip for today)
          setOpen(false)
        }}
        placeholder="Review 3 PRs"
        className="h-8 min-w-0 flex-1 rounded-md border border-zinc-300 px-2 text-[13px] dark:border-zinc-700 dark:bg-zinc-900"
      />
      <input
        aria-label="Target (optional)"
        inputMode="numeric"
        value={target}
        onChange={(e) => setTarget(e.target.value.replace(/\D/g, ''))}
        placeholder="Target"
        className="h-8 w-16 rounded-md border border-zinc-300 px-2 text-[13px] dark:border-zinc-700 dark:bg-zinc-900"
      />
      <Button type="submit">Add</Button>
    </form>
  )
}
