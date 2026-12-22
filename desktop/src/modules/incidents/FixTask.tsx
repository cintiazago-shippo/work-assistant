import { CheckCircle2, Hammer } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Button } from '@/shared/ui/Button'

import { type Investigation, useCreateFixTask } from './api'
import { ResolveDialog } from './StatusMenu'

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** *Create fix task* (INC-FR-07), or the link to it once made. */
export function FixTaskButton({ item }: { item: Investigation }) {
  const create = useCreateFixTask(item.id)
  if (item.fix_task_id) {
    return (
      <Link
        to={`/tasks/${item.fix_task_id}`}
        className="inline-flex items-center gap-1 text-indigo-600 hover:underline dark:text-indigo-400"
      >
        <Hammer className="size-3.5" aria-hidden />
        Fix task: {item.fix_task_title}
      </Link>
    )
  }
  if (!item.root_cause_md || item.root_cause_unknown) return null
  return (
    <span className="inline-flex items-center gap-2">
      <Button onClick={() => create.mutate()} disabled={create.isPending}>
        <Hammer className="size-3.5" aria-hidden />
        Create fix task
      </Button>
      {create.isError && (
        <span role="alert" className="text-red-700 dark:text-red-400">
          {message(create.error)}
        </span>
      )}
    </span>
  )
}

/** P4: the fix task is done — a hint to resolve; the investigation never resolves itself. */
export function FixTaskDoneHint({ item }: { item: Investigation }) {
  const [resolving, setResolving] = useState(false)
  if (!item.fix_task_done || !item.allowed_moves.includes('resolved')) return null
  return (
    <div
      role="status"
      className="flex items-center gap-2 rounded-lg border border-green-200 bg-green-50/70 px-3 py-2 text-[13px] dark:border-green-900 dark:bg-green-950/30"
    >
      <CheckCircle2 className="size-4 text-green-600" aria-hidden />
      <span className="flex-1">The fix task is done — resolve?</span>
      <Button variant="primary" onClick={() => setResolving(true)}>
        Resolve…
      </Button>
      {resolving && <ResolveDialog item={item} onClose={() => setResolving(false)} />}
    </div>
  )
}
