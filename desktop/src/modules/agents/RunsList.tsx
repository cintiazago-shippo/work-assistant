import { Plus } from 'lucide-react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import { useRuns } from './api'
import { since, usd } from './format'
import { StatusBadge } from './StatusBadge'

export function RunsList({
  selected,
  onSelect,
  onNew,
}: {
  selected: string | null
  onSelect: (id: string) => void
  onNew: () => void
}) {
  const runs = useRuns()

  return (
    <nav aria-label="Agent runs" className="flex min-h-0 flex-col gap-2">
      <Button variant="primary" className="justify-center" onClick={onNew}>
        <Plus className="size-3.5" aria-hidden /> New agent run
      </Button>
      {runs.isPending && <p className="px-1 text-zinc-500">Loading…</p>}
      {runs.isError && (
        <p role="alert" className="px-1 text-red-600">
          {runs.error.message}
        </p>
      )}
      {runs.data && runs.data.items.length === 0 && (
        <p className="px-1 text-[13px] text-zinc-500">No runs yet.</p>
      )}
      <ul className="min-h-0 space-y-1 overflow-y-auto">
        {runs.data?.items.map((run) => {
          const waiting = run.approvals.filter((a) => a.decision === null).length
          return (
            <li key={run.id}>
              <button
                type="button"
                aria-current={selected === run.id ? 'true' : undefined}
                onClick={() => onSelect(run.id)}
                className={cn(
                  'w-full space-y-1 rounded-md px-2 py-1.5 text-left',
                  selected === run.id
                    ? 'bg-zinc-200/70 dark:bg-zinc-800'
                    : 'hover:bg-zinc-100 dark:hover:bg-zinc-900',
                )}
              >
                <span className="line-clamp-2 text-[13px] font-medium">{run.title}</span>
                <span className="flex items-center gap-2 text-[11px] text-zinc-500">
                  <StatusBadge status={run.status} />
                  {waiting > 1 && <span>{waiting} waiting</span>}
                  <span>{usd(run.cost_usd)}</span>
                  <span className="ml-auto">{since(run.created_at)}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
