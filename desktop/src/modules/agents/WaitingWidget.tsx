import { Link } from 'react-router'

import { useWaitingRuns } from './api'
import { ApprovalCard } from './ApprovalCard'

/** Dashboard "Waiting for you" (DSH-FR-02): agent approvals, answerable in place. */
export function WaitingWidget() {
  const runs = useWaitingRuns()
  if (runs.isPending) return <p className="text-zinc-500">Loading…</p>
  if (runs.isError) throw runs.error

  const waiting = runs.data.items.flatMap((run) =>
    run.approvals.filter((a) => a.decision === null).map((approval) => ({ run, approval })),
  )
  if (waiting.length === 0) return <p className="text-zinc-500">Nothing is waiting for you.</p>
  return (
    <ul aria-label="Waiting for you" className="space-y-2">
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
    </ul>
  )
}
