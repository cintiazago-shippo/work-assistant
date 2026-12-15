import { Link } from 'react-router'

import { cn } from '@/shared/ui/cn'

import { useTasks } from './api'
import { ACTIVE, byUpdated, STATUS, statusLine, TONE } from './format'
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
        const line = statusLine(task)
        const parts = [STATUS[task.status].label, line.text]
        return (
          <li key={task.id} className="py-1.5">
            <Link to={`/tasks/${task.id}`} className="group block">
              <span className="flex min-w-0 items-center gap-2">
                <KeyChip task={task} />
                <span className="truncate group-hover:underline">{task.title}</span>
              </span>
              <span className={cn('text-xs', TONE[line.tone])}>{parts.join(' · ')}</span>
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
