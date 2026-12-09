import { cn } from '@/shared/ui/cn'

import type { RunStatus } from './api'
import { STATUS } from './format'

export function StatusBadge({ status }: { status: RunStatus }) {
  const { label, tone } = STATUS[status]
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium',
        tone,
      )}
    >
      {status === 'running' && (
        <span className="size-1.5 animate-pulse rounded-full bg-indigo-500" aria-hidden />
      )}
      {label}
    </span>
  )
}
