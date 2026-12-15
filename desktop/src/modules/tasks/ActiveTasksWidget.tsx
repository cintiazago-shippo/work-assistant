import { Link } from 'react-router'

import { cn } from '@/shared/ui/cn'

import { useTasks } from './api'
import { ACTIVE, byUpdated, plural, STATUS } from './format'
import { KeyChip } from './TaskBits'

const SHOWN = 5

/** Dashboard: tasks being planned, worked on or reviewed, latest first (F1, F3). */
export function ActiveTasksWidget() {
  const tasks = useTasks()
  if (tasks.isPending) return <p className="text-zinc-500">Loading…</p>
  if (tasks.isError) throw tasks.error // the widget frame shows an error tile

  const active = tasks.data.filter((t) => ACTIVE.includes(t.status)).sort(byUpdated)
  if (active.length === 0) {
    return <p className="py-2 text-center text-zinc-500">No active tasks.</p>
  }
  return (
    <ul aria-label="Active tasks" className="divide-y divide-zinc-100 dark:divide-zinc-900">
      {active.slice(0, SHOWN).map((task) => {
        const running = task.active_run_ids.length > 0
        const parts = [
          STATUS[task.status].label,
          running ? 'Agent running' : null,
          task.outcomes.length > 0 ? plural(task.outcomes.length, 'outcome') : null,
        ].filter(Boolean)
        return (
          <li key={task.id} className="py-1.5">
            <Link to={`/tasks/${task.id}`} className="group block">
              <span className="flex min-w-0 items-center gap-2">
                <KeyChip task={task} />
                <span className="truncate group-hover:underline">{task.title}</span>
              </span>
              <span
                className={cn(
                  'text-xs',
                  running ? 'text-indigo-600 dark:text-indigo-400' : 'text-zinc-500',
                )}
              >
                {parts.join(' · ')}
              </span>
            </Link>
          </li>
        )
      })}
      {active.length > SHOWN && (
        <li className="pt-1.5 text-xs text-zinc-500">+{active.length - SHOWN} more</li>
      )}
    </ul>
  )
}
