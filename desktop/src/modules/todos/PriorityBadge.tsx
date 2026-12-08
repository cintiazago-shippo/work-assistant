import { cn } from '@/shared/ui/cn'

import type { Priority } from './api'

const styles: Record<Priority, string> = {
  low: 'text-zinc-400',
  medium: 'hidden',
  high: 'text-amber-600 dark:text-amber-400',
  urgent: 'text-red-600 dark:text-red-400',
}

/** Shown for non-default priorities only: medium is the quiet default. */
export function PriorityBadge({ priority }: { priority: Priority }) {
  return (
    <span className={cn('text-[11px] font-semibold uppercase tracking-wide', styles[priority])}>
      {priority}
    </span>
  )
}
