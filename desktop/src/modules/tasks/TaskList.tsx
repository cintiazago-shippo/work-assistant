import { type KeyboardEvent, useState } from 'react'
import { useNavigate } from 'react-router'

import { cn } from '@/shared/ui/cn'

import type { Task } from './api'
import { ago, byUpdated } from './format'
import { StatusBadge } from './MoveMenu'
import { KeyChip, RepoChips } from './TaskBits'

/** The list view (F3): one row per task; j/k or the arrows move, Enter opens. */
export function TaskList({ tasks }: { tasks: Task[] }) {
  const navigate = useNavigate()
  const rows = [...tasks].sort(byUpdated)
  const [selected, setSelected] = useState(0)

  const onKeyDown = (event: KeyboardEvent) => {
    let next: number
    if (event.key === 'j' || event.key === 'ArrowDown')
      next = Math.min(rows.length - 1, selected + 1)
    else if (event.key === 'k' || event.key === 'ArrowUp') next = Math.max(0, selected - 1)
    else if (event.key === 'Enter') {
      const task = rows[selected]
      if (task) void navigate(`/tasks/${task.id}`)
      event.preventDefault()
      return
    } else return
    event.preventDefault()
    setSelected(next)
    document
      .querySelector<HTMLElement>(`[data-row="${next}"]`)
      ?.scrollIntoView?.({ block: 'nearest' })
  }

  return (
    <table
      tabIndex={0}
      aria-label="Tasks"
      onKeyDown={onKeyDown}
      className="w-full rounded-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
    >
      <thead className="text-[11px] tracking-wide text-zinc-500 uppercase">
        <tr className="border-b border-zinc-200 dark:border-zinc-800">
          <th className="px-3 py-2 font-semibold">Key</th>
          <th className="px-3 py-2 font-semibold">Title</th>
          <th className="px-3 py-2 font-semibold">Status</th>
          <th className="px-3 py-2 font-semibold">Repos</th>
          <th className="px-3 py-2 font-semibold">Updated</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((task, i) => (
          <tr
            key={task.id}
            data-row={i}
            aria-selected={i === selected}
            onClick={() => void navigate(`/tasks/${task.id}`)}
            className={cn(
              'cursor-pointer border-b border-zinc-100 hover:bg-zinc-50 dark:border-zinc-900 dark:hover:bg-zinc-900',
              i === selected && 'bg-indigo-50/60 dark:bg-indigo-950/30',
            )}
          >
            <td className="px-3 py-2 whitespace-nowrap">
              <KeyChip task={task} />
            </td>
            <td className="px-3 py-2 font-medium">{task.title}</td>
            <td className="px-3 py-2">
              <StatusBadge status={task.status} />
            </td>
            <td className="px-3 py-2">
              <RepoChips task={task} />
            </td>
            <td className="px-3 py-2 whitespace-nowrap text-zinc-500">{ago(task.updated_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
