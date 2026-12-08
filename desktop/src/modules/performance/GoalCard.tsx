import { Archive, Check, CornerLeftUp, Minus, Pencil, Plus, Sparkles } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import type { Goal } from './api'
import { PERIOD_TITLE } from './format'
import { ProgressBar } from './ProgressBar'

export interface GoalActions {
  check: (goal: Goal, done: boolean) => void
  setProgress: (goal: Goal, progress: number) => void
  edit: (goal: Goal) => void
  archive: (goal: Goal) => void
}

/** One goal: progress, its control (tick, −/+ or automatic) and its roll-up links. */
export function GoalCard({
  goal,
  parent,
  children,
  actions,
}: {
  goal: Goal
  parent?: Goal
  children: Goal[]
  actions: GoalActions
}) {
  const [confirmArchive, setConfirmArchive] = useState(false)

  return (
    <article
      aria-label={goal.title}
      className={cn(
        'group space-y-2 rounded-lg border p-3',
        goal.achieved
          ? 'border-emerald-200 bg-emerald-50/50 dark:border-emerald-900/60 dark:bg-emerald-950/20'
          : 'border-zinc-200 dark:border-zinc-800',
      )}
    >
      <div className="flex items-start gap-2">
        {goal.kind === 'checkbox' && (
          <button
            type="button"
            role="checkbox"
            aria-checked={goal.achieved}
            aria-label={goal.achieved ? `Untick ${goal.title}` : `Tick ${goal.title}`}
            onClick={() => actions.check(goal, !goal.achieved)}
            className={cn(
              'mt-0.5 flex size-4 shrink-0 items-center justify-center rounded border',
              goal.achieved
                ? 'border-emerald-600 bg-emerald-600 text-white'
                : 'border-zinc-400 hover:border-indigo-500 dark:border-zinc-600',
            )}
          >
            {goal.achieved && <Check className="size-3" aria-hidden />}
          </button>
        )}
        <h3 className="min-w-0 flex-1 font-medium">{goal.title}</h3>
        <span className="flex shrink-0 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100">
          <Button
            variant="ghost"
            className="h-6 px-1.5"
            aria-label={`Edit ${goal.title}`}
            onClick={() => actions.edit(goal)}
          >
            <Pencil className="size-3.5" aria-hidden />
          </Button>
          <Button
            variant="ghost"
            className={cn('h-6 px-1.5', confirmArchive && 'text-red-600')}
            aria-label={confirmArchive ? `Confirm archive ${goal.title}` : `Archive ${goal.title}`}
            onClick={() => (confirmArchive ? actions.archive(goal) : setConfirmArchive(true))}
            onBlur={() => setConfirmArchive(false)}
          >
            <Archive className="size-3.5" aria-hidden />
            {confirmArchive && <span className="text-xs">Archive?</span>}
          </Button>
        </span>
      </div>

      {goal.kind !== 'checkbox' && (
        <div className="space-y-1.5">
          <ProgressBar progress={goal.progress} target={goal.target} label={goal.title} />
          <div className="flex items-center gap-2 text-xs text-zinc-500">
            <span className={cn('font-medium', goal.achieved && 'text-emerald-600')}>
              {goal.progress} / {goal.target}
            </span>
            {goal.kind === 'todos_closed' ? (
              <span className="flex items-center gap-1">
                <Sparkles className="size-3" aria-hidden /> counted from your todos
              </span>
            ) : (
              <span className="ml-auto flex gap-1">
                <Button
                  className="h-6 px-1.5"
                  aria-label={`Decrease ${goal.title}`}
                  disabled={goal.progress === 0}
                  onClick={() => actions.setProgress(goal, goal.progress - 1)}
                >
                  <Minus className="size-3" aria-hidden />
                </Button>
                <Button
                  className="h-6 px-1.5"
                  aria-label={`Increase ${goal.title}`}
                  onClick={() => actions.setProgress(goal, goal.progress + 1)}
                >
                  <Plus className="size-3" aria-hidden />
                </Button>
              </span>
            )}
          </div>
        </div>
      )}

      {parent && (
        <p className="flex items-center gap-1 text-xs text-zinc-500">
          <CornerLeftUp className="size-3" aria-hidden />
          Part of {PERIOD_TITLE[parent.period.kind].toLowerCase()} goal “{parent.title}”
        </p>
      )}
      {children.length > 0 && (
        <ul aria-label={`Goals in ${goal.title}`} className="space-y-0.5 text-xs text-zinc-500">
          {children.map((child) => (
            <li key={child.id} className="flex items-center gap-1.5">
              <span
                className={cn(
                  'size-1.5 rounded-full',
                  child.achieved ? 'bg-emerald-500' : 'bg-zinc-300 dark:bg-zinc-600',
                )}
              />
              {child.title}
              <span className="text-zinc-400">
                ({PERIOD_TITLE[child.period.kind].toLowerCase()})
              </span>
            </li>
          ))}
        </ul>
      )}
    </article>
  )
}
