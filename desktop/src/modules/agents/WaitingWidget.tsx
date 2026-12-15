import { Link } from 'react-router'

import { useModules } from '@/shared/modules/context'

import { useWaitingRuns } from './api'
import { ApprovalCard } from './ApprovalCard'

/** Dashboard "Waiting for you" (DSH-FR-02): agent approvals, answerable in place, and what
 *  other modules add (`waitingItems`, e.g. plans to approve). */
export function WaitingWidget() {
  const runs = useWaitingRuns()
  const others = useModules().flatMap((m) => m.waitingItems ?? [])
  if (runs.isPending) return <p className="text-zinc-500">Loading…</p>
  if (runs.isError) throw runs.error

  const waiting = runs.data.items.flatMap((run) =>
    run.approvals.filter((a) => a.decision === null).map((approval) => ({ run, approval })),
  )
  return (
    <>
      <ul aria-label="Waiting for you" className="peer space-y-2">
        {waiting.map(({ run, approval }) => (
          <li key={approval.id} className="space-y-1">
            <ApprovalCard runId={run.id} runTitle={run.title} approval={approval} />
            <Link
              to={`/agents?run=${run.id}`}
              className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
            >
              Open the run
            </Link>
          </li>
        ))}
        {others.map((Items, i) => (
          <Items key={i} />
        ))}
      </ul>
      {/* Shown when no approval and no module item is listed. */}
      <p className="hidden text-zinc-500 peer-empty:block">Nothing is waiting for you.</p>
    </>
  )
}
