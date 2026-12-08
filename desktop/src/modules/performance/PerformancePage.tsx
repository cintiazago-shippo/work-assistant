import { Target } from 'lucide-react'

import { EmptyState } from '@/shared/ui/EmptyState'

import { useGoals } from './api'

/** Minimal goals list until the Goals UI slice (S1.6, docs/plans/M1-daily-core.md). */
export function PerformancePage() {
  const goals = useGoals()

  return (
    <div className="mx-auto max-w-2xl space-y-4 py-6">
      {goals.isPending && <p className="text-zinc-500">Loading…</p>}
      {goals.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Could not load goals: {goals.error.message}
        </p>
      )}
      {goals.isSuccess && goals.data.goals.length === 0 && (
        <EmptyState icon={Target} title="No goals yet">
          Goals for the day, week and month arrive in the next update.
        </EmptyState>
      )}
      {goals.isSuccess && goals.data.goals.length > 0 && (
        <ul className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800">
          {goals.data.goals.map((goal) => (
            <li key={goal.id} className="flex justify-between px-3 py-2">
              <span>{goal.title}</span>
              <span className="text-zinc-500">
                {goal.period.kind} · {goal.progress}/{goal.target}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
