import { Check, RefreshCw } from 'lucide-react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import {
  type Day,
  type Suggestion,
  useAddSuggestion,
  useDismissSuggestion,
  useRunCoach,
} from './days'

const DAY_CAP = 0.2

function actionLabel(s: Suggestion): string {
  if (s.action.kind === 'todo') return 'Add todo for tomorrow'
  return s.action.period === 'week' ? 'Add week goal' : 'Add day goal'
}

/** The day coach panel (PRF-FR-13, 14; S4.3): suggestions citing the day's facts. */
export function DayCoach({
  day,
  route,
  beforeRun,
}: {
  day: Day
  route: string
  /** Saves pending reflections first, so the coach reads them. */
  beforeRun?: () => Promise<void>
}) {
  const run = useRunCoach(route)
  const add = useAddSuggestion(route)
  const dismiss = useDismissSuggestion(route)
  const open = day.status === 'open'
  const running = day.coach.status === 'running'
  const chips = new Map(day.facts.map((f) => [f.id, f.chips]))
  const visible = day.suggestions.filter((s) => s.state !== 'dismissed')
  const error = run.error ?? add.error ?? dismiss.error

  return (
    <section
      aria-label="Day coach"
      className="space-y-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 dark:border-indigo-900 dark:bg-indigo-950/20"
    >
      <div className="flex items-center gap-2">
        <h3 className="m-0 flex-1 text-xs font-semibold tracking-wide text-indigo-700 uppercase dark:text-indigo-300">
          Day coach · for tomorrow
        </h3>
        {open && (
          <Button
            variant="ghost"
            className="h-7 px-1.5 text-xs text-indigo-700 dark:text-indigo-300"
            disabled={running || run.isPending}
            onClick={() =>
              void (beforeRun?.() ?? Promise.resolve()).then(() => run.mutate(undefined))
            }
          >
            <RefreshCw className="size-3" aria-hidden />
            {day.coach_runs_left > 0 ? `Regenerate (${day.coach_runs_left} left)` : 'Regenerate'}
          </Button>
        )}
      </div>
      <p className="text-xs text-zinc-600 dark:text-zinc-400">
        {day.coach.source === 'ai'
          ? `AI · $${day.coach.cost_usd.toFixed(2)} of $${DAY_CAP.toFixed(2)} today · from today's data and your reflections`
          : day.coach.source === 'rules'
            ? (day.coach.note ?? 'From rules')
            : 'Suggestions come from the day’s data.'}
      </p>
      {error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {error.message}
        </p>
      )}
      {running && (
        <div role="status" className="space-y-1.5">
          <p className="text-[13px] text-zinc-700 dark:text-zinc-300">Writing suggestions…</p>
          <div className="flex flex-wrap gap-1">
            {day.facts.map((f) => (
              <span
                key={f.id}
                className="rounded-md bg-white px-1.5 py-0.5 text-[11px] text-zinc-700 dark:bg-zinc-900 dark:text-zinc-300"
              >
                {f.text}
              </span>
            ))}
          </div>
        </div>
      )}
      {!running &&
        visible.map((s) => (
          <article
            key={s.id}
            aria-label={s.title}
            className="flex flex-col gap-1.5 rounded-lg border border-indigo-100 bg-white px-3 py-2.5 dark:border-indigo-900 dark:bg-zinc-900"
          >
            <div className="leading-snug font-semibold">{s.title}</div>
            <div className="text-[13px] leading-snug text-zinc-600 dark:text-zinc-400">{s.why}</div>
            <div className="flex flex-wrap gap-1">
              {s.fact_ids
                .flatMap((id) => chips.get(id) ?? [])
                .map((chip) => (
                  <span
                    key={chip}
                    className="rounded-md bg-zinc-100 px-1.5 py-0.5 text-[11px] text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                  >
                    {chip}
                  </span>
                ))}
            </div>
            {s.state === 'added' ? (
              <div className="flex items-center justify-end gap-1 text-[13px] font-medium text-green-700 dark:text-green-400">
                <Check className="size-3.5" aria-hidden />
                {s.made}
              </div>
            ) : (
              open && (
                <div className="flex justify-end gap-1.5">
                  <Button
                    className="h-7 text-[13px]"
                    disabled={dismiss.isPending}
                    onClick={() => dismiss.mutate(s.id)}
                  >
                    Dismiss
                  </Button>
                  <Button
                    variant="primary"
                    className={cn('h-7 text-[13px]')}
                    disabled={add.isPending}
                    onClick={() => add.mutate(s.id)}
                  >
                    {actionLabel(s)}
                  </Button>
                </div>
              )
            )}
          </article>
        ))}
    </section>
  )
}
