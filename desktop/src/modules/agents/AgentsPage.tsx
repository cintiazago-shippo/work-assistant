import { Bot } from 'lucide-react'
import { useSearchParams } from 'react-router'

import { EmptyState } from '@/shared/ui/EmptyState'

import { NewRunForm } from './NewRunForm'
import { RunsList } from './RunsList'
import { RunView } from './RunView'

/** Agents (specs/04): runs on the left, the selected run or a new one on the right.
 *  `?run=<id>` selects a run, `?new` opens the form (deep links from notifications). */
export function AgentsPage() {
  const [params, setParams] = useSearchParams()
  const runId = params.get('run')
  const creating = params.has('new')

  return (
    <div className="grid h-full min-h-0 grid-cols-[280px_1fr] gap-6 py-4">
      <RunsList
        selected={runId}
        onSelect={(id) => setParams({ run: id })}
        onNew={() => setParams({ new: '' })}
      />
      <div className="min-h-0 min-w-0">
        {creating ? (
          <NewRunForm
            onStarted={(run) => setParams({ run: run.id })}
            onCancel={() => setParams({})}
          />
        ) : runId ? (
          <RunView key={runId} runId={runId} />
        ) : (
          <EmptyState icon={Bot} title="Agents work for you here">
            Start a run, follow its live log, and approve anything that leaves your machine: pushes,
            pull requests, comments.
          </EmptyState>
        )}
      </div>
    </div>
  )
}
