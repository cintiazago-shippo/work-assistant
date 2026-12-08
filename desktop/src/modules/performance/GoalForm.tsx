import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'

import type { Goal, GoalChanges, GoalKind, NewGoal, PeriodKind } from './api'
import { PARENT_PERIODS, PERIOD_TITLE } from './format'

const KINDS: { id: GoalKind; label: string }[] = [
  { id: 'todos_closed', label: 'Close N todos (counts itself)' },
  { id: 'checkbox', label: 'Checkbox' },
  { id: 'counter', label: 'Counter (I update it)' },
]

const field =
  'h-8 rounded-md border border-zinc-300 bg-transparent px-2 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700'

/**
 * Create a goal for `period` (PRF-FR-01) or edit `goal`. Parents are the goals of longer
 * periods on screen (PRF-FR-03).
 */
export function GoalForm({
  period,
  day,
  goal,
  parents,
  pending,
  error,
  onCreate,
  onEdit,
  onCancel,
}: {
  period: PeriodKind
  day: string
  goal?: Goal
  parents: Goal[]
  pending: boolean
  error: Error | null
  onCreate?: (goal: NewGoal) => void
  onEdit?: (changes: GoalChanges) => void
  onCancel: () => void
}) {
  const [title, setTitle] = useState(goal?.title ?? '')
  const [kind, setKind] = useState<GoalKind>(goal?.kind ?? 'todos_closed')
  const [target, setTarget] = useState(String(goal?.target ?? 3))
  const [parentId, setParentId] = useState(goal?.parent_id ?? '')
  const candidates = parents.filter((p) => PARENT_PERIODS[period].includes(p.period.kind))
  const hasTarget = kind !== 'checkbox'

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    const targetValue = hasTarget ? Number(target) : undefined
    if (!goal) {
      onCreate?.({
        title: title.trim(),
        period,
        kind,
        target: targetValue ?? null,
        date: day,
        parent_id: parentId || null,
      })
      return
    }
    const changes: GoalChanges = {}
    if (title.trim() !== goal.title) changes.title = title.trim()
    if (targetValue !== undefined && targetValue !== goal.target) changes.target = targetValue
    if ((parentId || null) !== goal.parent_id) changes.parent_id = parentId || null
    onEdit?.(changes)
  }

  return (
    <form
      onSubmit={submit}
      onKeyDown={(e) => e.key === 'Escape' && onCancel()}
      aria-label={goal ? `Edit ${goal.title}` : `New ${PERIOD_TITLE[period].toLowerCase()} goal`}
      className="space-y-2 rounded-lg border border-indigo-300 p-3 dark:border-indigo-800"
    >
      <input
        aria-label="Goal"
        autoFocus
        placeholder="e.g. Close 5 todos, Review 3 PRs"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        className={`${field} w-full`}
      />
      <div className="flex flex-wrap gap-2">
        {!goal && (
          <select
            aria-label="Kind"
            value={kind}
            onChange={(e) => setKind(e.target.value as GoalKind)}
            className={field}
          >
            {KINDS.map((k) => (
              <option key={k.id} value={k.id}>
                {k.label}
              </option>
            ))}
          </select>
        )}
        {hasTarget && (
          <input
            aria-label="Target"
            type="number"
            min={1}
            max={1000}
            required
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            className={`${field} w-20`}
          />
        )}
        {candidates.length > 0 && (
          <select
            aria-label="Part of"
            value={parentId}
            onChange={(e) => setParentId(e.target.value)}
            className={`${field} min-w-0 flex-1`}
          >
            <option value="">Not part of a longer goal</option>
            {candidates.map((p) => (
              <option key={p.id} value={p.id}>
                {PERIOD_TITLE[p.period.kind]}: {p.title}
              </option>
            ))}
          </select>
        )}
      </div>
      {error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {error.message}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={pending}>
          {goal ? 'Save' : 'Add goal'}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}
