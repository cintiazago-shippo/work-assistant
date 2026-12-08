import { Check } from 'lucide-react'

import { cn } from '@/shared/ui/cn'

import { type Goal, useGoalProgress, useGoals } from './api'
import { PERIOD_TITLE } from './format'
import { ProgressBar } from './ProgressBar'

function DayGoal({ goal, onTick }: { goal: Goal; onTick: (goal: Goal) => void }) {
  return (
    <li aria-label={goal.title} className="space-y-1">
      <div className="flex items-center gap-2">
        {goal.kind === 'checkbox' && (
          <button
            type="button"
            role="checkbox"
            aria-checked={goal.achieved}
            aria-label={goal.achieved ? `Untick ${goal.title}` : `Tick ${goal.title}`}
            onClick={() => onTick(goal)}
            className={cn(
              'flex size-4 shrink-0 items-center justify-center rounded border',
              goal.achieved
                ? 'border-emerald-600 bg-emerald-600 text-white'
                : 'border-zinc-400 dark:border-zinc-600',
            )}
          >
            {goal.achieved && <Check className="size-3" aria-hidden />}
          </button>
        )}
        <span
          className={cn(
            'min-w-0 flex-1 truncate',
            goal.achieved && 'text-emerald-700 dark:text-emerald-400',
          )}
        >
          {goal.title}
        </span>
        {goal.kind !== 'checkbox' && (
          <span className="shrink-0 text-xs text-zinc-500">
            {goal.progress}/{goal.target}
          </span>
        )}
      </div>
      {goal.kind !== 'checkbox' && (
        <ProgressBar progress={goal.progress} target={goal.target} label={goal.title} />
      )}
    </li>
  )
}

function Mini({ label, goals }: { label: string; goals: Goal[] }) {
  if (goals.length === 0) return null
  const achieved = goals.filter((g) => g.achieved).length
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs text-zinc-500">
        <span>{label}</span>
        <span>
          {achieved}/{goals.length} achieved
        </span>
      </div>
      <ProgressBar progress={achieved} target={goals.length} label={`${label} goals`} />
    </div>
  )
}

/** Dashboard: today's goals with their progress, plus week and month at a glance (F1, F6). */
export function GoalsWidget() {
  const goals = useGoals()
  const progress = useGoalProgress()

  if (goals.isPending) return <p className="text-zinc-500">Loading…</p>
  if (goals.isError) throw goals.error

  const of = (kind: Goal['period']['kind']) =>
    goals.data.goals.filter((g) => g.period.kind === kind)
  const day = of('day')

  return (
    <div className="space-y-4">
      {day.length === 0 ? (
        <p className="text-zinc-500">No goals for today yet.</p>
      ) : (
        <ul aria-label="Today's goals" className="space-y-3">
          {day.map((goal) => (
            <DayGoal
              key={goal.id}
              goal={goal}
              onTick={(g) => progress.mutate({ goal: g, done: !g.achieved })}
            />
          ))}
        </ul>
      )}
      <Mini label={PERIOD_TITLE.week} goals={of('week')} />
      <Mini label={PERIOD_TITLE.month} goals={of('month')} />
    </div>
  )
}
