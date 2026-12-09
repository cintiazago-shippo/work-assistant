import { ShieldQuestion } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'

import { type Approval, useAnswerApproval } from './api'

/**
 * What the agent wants to do, waiting for me (specs/04 §5). The note goes back to the
 * agent with the answer ("not yet: run the tests first").
 */
export function ApprovalCard({
  runId,
  runTitle,
  approval,
}: {
  runId: string
  runTitle?: string
  approval: Approval
}) {
  const [note, setNote] = useState('')
  const answer = useAnswerApproval()
  const reply = (approved: boolean) =>
    answer.mutate({ runId, approvalId: approval.id, approved, note: note.trim() })

  return (
    <article
      aria-label={`Approval: ${approval.action}`}
      className="space-y-2 rounded-lg border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-900/60 dark:bg-amber-950/20"
    >
      <header className="flex items-center gap-2">
        <ShieldQuestion className="size-4 shrink-0 text-amber-600" aria-hidden />
        <h3 className="font-medium">
          {runTitle ? `${runTitle}: ` : ''}wants to {approval.action}
        </h3>
      </header>
      <pre className="max-h-40 overflow-auto rounded bg-white px-2 py-1.5 font-mono text-xs whitespace-pre-wrap dark:bg-zinc-900">
        {approval.detail}
      </pre>
      <div className="flex flex-wrap gap-2">
        <input
          aria-label="Note for the agent"
          placeholder="Note for the agent (optional)"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) reply(true)
          }}
          className="h-8 min-w-40 flex-1 rounded-md border border-zinc-300 bg-white px-2 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700 dark:bg-zinc-900"
        />
        <Button variant="primary" disabled={answer.isPending} onClick={() => reply(true)}>
          Approve
        </Button>
        <Button disabled={answer.isPending} onClick={() => reply(false)}>
          Deny
        </Button>
      </div>
      {answer.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {answer.error.message}
        </p>
      )}
    </article>
  )
}
