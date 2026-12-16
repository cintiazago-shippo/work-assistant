import { ExternalLink, GitPullRequest } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import {
  type PullRequest,
  type StepRun,
  type Task,
  useDismissPr,
  useOpenPr,
  useProposePr,
} from './api'
import { AfterMerge, PrBadges } from './PrStatus'

const FIELD =
  'w-full rounded-md border border-zinc-300 bg-transparent px-2.5 py-1.5 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700'

/**
 * A done step's draft PR (S3.6, M3-D28/D29): the card asking me to open it — title and
 * body editable, base branch, diff stat and commits — then the open PR. Each *Approve*
 * opens this one PR: the app pushes the step's branch and runs `gh pr create --draft`.
 */
export function StepPr({
  task,
  run,
  contextIds,
}: {
  task: Task
  run: StepRun
  contextIds?: string[]
}) {
  const pr = run.pr
  const propose = useProposePr()
  if (run.status !== 'done') return null
  const closedTask = task.status === 'done' || task.status === 'cancelled'
  if (closedTask && !pr?.number) return null // a finished task opens no new PRs
  if (
    !closedTask &&
    (pr?.status === 'proposed' || pr?.status === 'failed' || pr?.status === 'opening')
  ) {
    return <PrCard key={`${pr.head}-${pr.status}`} task={task} n={run.n} pr={pr} />
  }
  const closed = pr?.sync?.state === 'merged' || pr?.sync?.state === 'closed'
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {pr?.number && pr.url && (
          <a
            href={pr.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:underline dark:text-indigo-400"
          >
            <GitPullRequest className="size-3.5" aria-hidden />#{pr.number}
            <ExternalLink className="size-3" aria-hidden />
          </a>
        )}
        {pr?.number && <PrBadges pr={pr} />}
        {!closed && (
          <Button
            variant="ghost"
            className="h-6 px-2 text-xs"
            disabled={propose.isPending}
            onClick={() => propose.mutate({ taskId: task.id, n: run.n })}
          >
            {pr?.number ? 'Push new commits' : 'Open PR'}
          </Button>
        )}
        {propose.isError && (
          <span role="alert" className="text-red-600 dark:text-red-400">
            {propose.error.message}
          </span>
        )}
      </div>
      <AfterMerge task={task} run={run} contextIds={contextIds} />
    </div>
  )
}

function PrCard({ task, n, pr }: { task: Task; n: number; pr: PullRequest }) {
  const open = useOpenPr()
  const dismiss = useDismissPr()
  const [title, setTitle] = useState(pr.title)
  const [body, setBody] = useState(pr.body)
  const opening = pr.status === 'opening' || open.isPending
  const update = pr.number !== null
  // A stacked PR targets the previous step's branch: that one must be on GitHub first.
  const before = task.steps.find((s) => s.branch === pr.base)
  const waitsFor = !update && before && !before.pr?.number ? before.n : null
  const error = open.error?.message ?? dismiss.error?.message ?? pr.error

  return (
    <section
      aria-label={`Draft PR for step ${n}`}
      className="space-y-2 rounded-lg border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-800 dark:bg-amber-950/30"
    >
      <p className="flex items-center gap-1.5 text-xs font-semibold text-amber-800 dark:text-amber-300">
        <GitPullRequest className="size-3.5" aria-hidden />
        {pr.rewritten
          ? `Force-push the rebased branch to #${pr.number}?`
          : update
            ? `Push the new commits to #${pr.number}?`
            : 'Open a draft PR?'}
      </p>
      {!update && (
        <>
          <input
            aria-label="PR title"
            value={title}
            maxLength={120}
            onChange={(e) => setTitle(e.target.value)}
            className={cn(FIELD, 'font-medium')}
          />
          <textarea
            aria-label="PR description"
            value={body}
            rows={6}
            onChange={(e) => setBody(e.target.value)}
            className={cn(FIELD, 'font-mono text-xs')}
          />
        </>
      )}
      <p className="font-mono text-xs text-zinc-600 dark:text-zinc-400">
        {pr.head} → {pr.base}
      </p>
      <details className="text-xs">
        <summary className="cursor-pointer text-zinc-600 dark:text-zinc-400">
          {pr.commits.length} {pr.commits.length === 1 ? 'commit' : 'commits'} · files changed
        </summary>
        <ul aria-label="Commits" className="mt-1 space-y-0.5">
          {pr.commits.map((c) => (
            <li key={c.sha} className="truncate">
              <span className="font-mono text-zinc-500">{c.sha.slice(0, 7)}</span> {c.subject}
            </li>
          ))}
        </ul>
        {pr.diff_stat && (
          <pre className="mt-1 max-h-40 overflow-auto rounded bg-white/70 p-2 text-[11px] dark:bg-zinc-900/60">
            {pr.diff_stat}
          </pre>
        )}
      </details>
      {pr.rewritten && (
        <p className="text-xs text-zinc-600 dark:text-zinc-400">
          The branch was rebased, so it replaces what&apos;s on GitHub (with a lease: only if nobody
          pushed to it since).
        </p>
      )}
      {waitsFor !== null && (
        <p className="text-xs text-zinc-600 dark:text-zinc-400">
          Open step {waitsFor}&apos;s PR first: this one targets its branch.
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        {!update && (
          <Button
            variant="secondary"
            disabled={opening || dismiss.isPending}
            onClick={() => dismiss.mutate({ taskId: task.id, n })}
          >
            Not now
          </Button>
        )}
        <Button
          variant="primary"
          disabled={opening || !title.trim() || waitsFor !== null}
          onClick={() => open.mutate({ taskId: task.id, n, title: title.trim(), body })}
        >
          {opening
            ? 'Opening…'
            : pr.rewritten
              ? `Approve force-push to #${pr.number}`
              : update
                ? `Approve and push to #${pr.number}`
                : pr.status === 'failed'
                  ? 'Try again'
                  : 'Approve and open draft PR'}
        </Button>
      </div>
    </section>
  )
}
