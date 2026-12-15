import { type DragEvent, type KeyboardEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { cn } from '@/shared/ui/cn'

import { type Task, type TaskStatus, useChangeStatus } from './api'
import { BOARD, byUpdated, STATUS, statusLine } from './format'
import { MoveMenu } from './MoveMenu'
import { KeyChip, RepoChips } from './TaskBits'

const DRAG_TYPE = 'application/x-wa-task'

/**
 * The board (F3): one column per status. Cards move by drag and drop or with *Move to…*
 * (M3-D12); arrow keys move between cards, Enter opens one and `m` opens its menu.
 */
export function TaskBoard({ tasks }: { tasks: Task[] }) {
  const move = useChangeStatus()
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [menuFor, setMenuFor] = useState<string | null>(null)
  const [over, setOver] = useState<TaskStatus | null>(null)
  const navigate = useNavigate()

  const moveTask = (task: Task, status: TaskStatus) => {
    if (task.status === status) return
    setErrors((current) =>
      Object.fromEntries(Object.entries(current).filter(([id]) => id !== task.id)),
    )
    move.mutate(
      { task, status },
      { onError: (error) => setErrors((e) => ({ ...e, [task.id]: error.message })) },
    )
  }

  const columns = BOARD.map((status) => ({
    status,
    items: tasks.filter((t) => t.status === status).sort(byUpdated),
  }))

  const onDrop = (event: DragEvent, status: TaskStatus) => {
    event.preventDefault()
    setOver(null)
    const id = event.dataTransfer.getData(DRAG_TYPE)
    const task = tasks.find((t) => t.id === id)
    if (task) moveTask(task, status)
  }

  const onCardKey = (
    event: KeyboardEvent<HTMLAnchorElement>,
    task: Task,
    col: number,
    row: number,
  ) => {
    const focus = (c: number, r: number) => {
      const column = columns[c]
      if (!column || column.items.length === 0) return false
      const target = column.items[Math.min(r, column.items.length - 1)]
      document.querySelector<HTMLElement>(`[data-card="${target?.id}"]`)?.focus()
      return true
    }
    if (event.key === 'ArrowDown') focus(col, row + 1)
    else if (event.key === 'ArrowUp') focus(col, Math.max(0, row - 1))
    else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      const step = event.key === 'ArrowRight' ? 1 : -1
      for (let c = col + step; c >= 0 && c < columns.length; c += step) if (focus(c, row)) break
    } else if (event.key === 'm') setMenuFor(task.id)
    else return
    event.preventDefault()
  }

  return (
    <div className="grid min-w-0 grid-cols-5 items-start gap-3" aria-label="Tasks board">
      {columns.map(({ status, items }, col) => (
        <section
          key={status}
          aria-label={STATUS[status].label}
          onDragOver={(event) => {
            if (!event.dataTransfer.types.includes(DRAG_TYPE)) return
            event.preventDefault()
            setOver(status)
          }}
          onDragLeave={() => setOver((s) => (s === status ? null : s))}
          onDrop={(event) => onDrop(event, status)}
          className={cn(
            'min-w-0 rounded-xl border border-zinc-200 bg-zinc-50 p-2 dark:border-zinc-800 dark:bg-zinc-900/40',
            over === status && 'border-indigo-400 bg-indigo-50/60 dark:bg-indigo-950/40',
          )}
        >
          <h2 className="flex items-center gap-2 px-1.5 pt-1 pb-2 text-[11px] font-semibold tracking-wide text-zinc-600 uppercase dark:text-zinc-400">
            <span className={cn('size-2 rounded-full', STATUS[status].dot)} aria-hidden />
            {STATUS[status].label}
            <span className="font-normal text-zinc-400">{items.length}</span>
          </h2>
          <ul className="space-y-2">
            {items.map((task, row) => {
              const line = statusLine(task)
              return (
                <li
                  key={task.id}
                  draggable
                  aria-label={task.jira ? `${task.jira.key} ${task.title}` : task.title}
                  onDragStart={(event) => {
                    event.dataTransfer.setData(DRAG_TYPE, task.id)
                    event.dataTransfer.effectAllowed = 'move'
                  }}
                  className="cursor-grab space-y-1.5 rounded-lg border border-zinc-200 bg-white p-2.5 shadow-xs active:cursor-grabbing dark:border-zinc-800 dark:bg-zinc-950"
                >
                  <div className="flex items-center justify-between gap-2">
                    <KeyChip task={task} />
                    <MoveMenu
                      task={task}
                      open={menuFor === task.id}
                      onOpenChange={(open) => setMenuFor(open ? task.id : null)}
                      onMove={(status) => moveTask(task, status)}
                    />
                  </div>
                  <Link
                    to={`/tasks/${task.id}`}
                    data-card={task.id}
                    onKeyDown={(event) => onCardKey(event, task, col, row)}
                    className="line-clamp-3 block text-[13px] leading-snug font-medium outline-none hover:text-indigo-700 focus-visible:rounded focus-visible:ring-2 focus-visible:ring-indigo-500"
                  >
                    {task.title}
                  </Link>
                  <RepoChips task={task} />
                  {line.text === 'No repo yet: pick one' ? (
                    <button
                      type="button"
                      onClick={() => void navigate(`/tasks/${task.id}?repos=1`)}
                      className="text-left text-xs text-zinc-500 hover:text-indigo-600 hover:underline"
                    >
                      {line.text}
                    </button>
                  ) : (
                    <p
                      className={cn(
                        'text-xs',
                        line.tone === 'active'
                          ? 'text-indigo-600 dark:text-indigo-400'
                          : 'text-zinc-500',
                      )}
                    >
                      {line.text}
                    </p>
                  )}
                  {errors[task.id] && (
                    <p role="alert" className="text-xs text-red-600 dark:text-red-400">
                      {errors[task.id]}
                    </p>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </div>
  )
}
