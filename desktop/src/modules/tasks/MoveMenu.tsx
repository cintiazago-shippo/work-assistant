import { ChevronDown, MoreHorizontal } from 'lucide-react'

import { Menu } from '@/shared/ui/Menu'
import { cn } from '@/shared/ui/cn'

import type { Task, TaskStatus } from './api'
import { ALL_STATUSES, STATUS } from './format'

/** *Move to…*: the keyboard way to change a task's status (M3-D12). */
export function MoveMenu({
  task,
  onMove,
  open,
  onOpenChange,
  variant = 'icon',
}: {
  task: Task
  onMove: (status: TaskStatus) => void
  open?: boolean
  onOpenChange?: (open: boolean) => void
  /** `badge`: the status badge itself opens the menu (task header). */
  variant?: 'icon' | 'badge'
}) {
  const label = task.jira ? `Move ${task.jira.key}` : `Move ${task.title}`
  return (
    <Menu
      label={label}
      open={open}
      onOpenChange={onOpenChange}
      align={variant === 'icon' ? 'end' : 'start'}
      trigger={
        variant === 'badge' ? (
          <StatusBadge status={task.status} menu />
        ) : (
          <span className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800">
            <MoreHorizontal className="size-4" aria-hidden />
          </span>
        )
      }
      items={ALL_STATUSES.map((status) => ({
        id: status,
        disabled: status === task.status,
        label: (
          <>
            <span className={cn('size-2 rounded-full', STATUS[status].dot)} aria-hidden />
            Move to {STATUS[status].label}
          </>
        ),
        onSelect: () => onMove(status),
      }))}
    />
  )
}

export function StatusBadge({ status, menu = false }: { status: TaskStatus; menu?: boolean }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium',
        STATUS[status].badge,
      )}
    >
      {STATUS[status].label}
      {menu && <ChevronDown className="size-3" aria-hidden />}
    </span>
  )
}
