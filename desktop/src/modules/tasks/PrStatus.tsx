import { RefreshCw } from 'lucide-react'
import { useEffect, useRef } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import {
  type PullRequest,
  type StepRun,
  type Task,
  useCleanUp,
  useDismissDone,
  useRebaseStep,
  useRetargetPr,
  useSyncPrs,
} from './api'
import { ago } from './format'

const PILL = 'rounded px-1.5 py-0.5 text-[11px] font-medium'
const GREEN = 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300'
const RED = 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'
const GREY = 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400'
const VIOLET = 'bg-violet-50 text-violet-700 dark:bg-violet-950 dark:text-violet-300'
const AMBER = 'bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300'

/** "Draft · CI passing · Approved", "Merged", "Closed" (S3.7, M3-D4). */
export function PrBadges({ pr }: { pr: PullRequest }) {
  const sync = pr.sync
  if (!sync) return <span className={cn(PILL, GREY)}>Draft</span>
  if (sync.state === 'merged') return <span className={cn(PILL, VIOLET)}>Merged</span>
  if (sync.state === 'closed') return <span className={cn(PILL, GREY)}>Closed</span>
  const ci = {
    passing: ['CI passing', GREEN],
    failing: ['CI failing', RED],
    running: ['CI running', GREY],
    none: null,
  }[sync.ci]
  const review = {
    approved: ['Approved', GREEN],
    changes_requested: ['Changes requested', AMBER],
    review_required: ['Review required', GREY],
  }[sync.review]
  return (
    <span className="inline-flex flex-wrap gap-1">
      <span className={cn(PILL, GREY)}>Draft</span>
      {ci && <span className={cn(PILL, ci[1])}>{ci[0]}</span>}
      <span className={cn(PILL, review[1])}>{review[0]}</span>
    </span>
  )
}

/** The retarget card (M3-D32) and *Rebase onto main* (M3-D33) on a step with an open PR. */
export function AfterMerge({
  task,
  run,
  contextIds,
}: {
  task: Task
  run: StepRun
  contextIds?: string[]
}) {
  const retarget = useRetargetPr()
  const rebase = useRebaseStep()
  const pr = run.pr
  if (!pr?.number) return null
  const base = task.repos.find((r) => r.path === task.plan?.steps[run.n - 1]?.repo_path)
  const target = base?.base_branch ?? 'the base branch'
  const error = retarget.error?.message ?? rebase.error?.message
  return (
    <>
      {task.retarget_steps.includes(run.n) && (
        <section
          aria-label={`Retarget PR for step ${run.n}`}
          className="space-y-2 rounded-lg border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-800 dark:bg-amber-950/30"
        >
          <p className="text-xs font-semibold text-amber-800 dark:text-amber-300">
            Retarget #{pr.number} to {target}?
          </p>
          <p className="text-xs text-zinc-600 dark:text-zinc-400">
            The PR it was stacked on is merged; GitHub didn&apos;t move this one. Approving changes
            its base on GitHub.
          </p>
          <div className="flex justify-end">
            <Button
              variant="primary"
              disabled={retarget.isPending}
              onClick={() => retarget.mutate({ taskId: task.id, n: run.n })}
            >
              Approve retarget
            </Button>
          </div>
        </section>
      )}
      {task.rebase_steps.includes(run.n) && run.status === 'done' && pr.status === 'open' && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-600 dark:text-zinc-400">
          <span>
            Its base PR was merged: rebase onto {target} so #{pr.number} only shows this step&apos;s
            commits.
          </span>
          <Button
            variant="secondary"
            className="h-6 px-2 text-xs"
            disabled={rebase.isPending}
            onClick={() => rebase.mutate({ taskId: task.id, n: run.n, contextIds })}
          >
            Rebase onto {target}
          </Button>
        </div>
      )}
      {error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
    </>
  )
}

/** The task's open PRs: read again when the task opens (if older than 1 min) and on
 * *Refresh* (M3-D4). */
export function PrSyncBar({ task }: { task: Task }) {
  const sync = useSyncPrs()
  const asked = useRef(false)
  const open = task.steps.some(
    (s) => s.pr?.number && s.pr.sync?.state !== 'merged' && s.pr.sync?.state !== 'closed',
  )
  const { mutate } = sync
  const syncedAt = task.prs_synced_at
  useEffect(() => {
    const stale = !syncedAt || Date.now() - new Date(syncedAt).getTime() > 60_000
    if (open && stale && !asked.current) {
      asked.current = true
      mutate(task.id)
    }
  }, [open, syncedAt, mutate, task.id])
  if (!task.steps.some((s) => s.pr?.number)) return null
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-500">
      <span>
        {task.prs_synced_at ? `PRs checked ${ago(task.prs_synced_at)}` : 'PRs not checked yet'}
      </span>
      {task.prs_sync_error && (
        <span className="text-amber-700 dark:text-amber-400">
          — couldn&apos;t reach GitHub: {task.prs_sync_error}
        </span>
      )}
      <Button
        variant="ghost"
        className="h-6 px-2 text-xs"
        disabled={sync.isPending}
        onClick={() => sync.mutate(task.id)}
      >
        <RefreshCw className={cn('mr-1 size-3', sync.isPending && 'animate-spin')} aria-hidden />
        Refresh
      </Button>
    </div>
  )
}

/** "All PRs merged — mark done?" (M3-D5, D35): never moves the task by itself. */
export function DoneHint({ task, onDone }: { task: Task; onDone: () => void }) {
  const dismiss = useDismissDone()
  if (!task.done_suggested) return null
  return (
    <div
      role="region"
      aria-label="All PRs merged"
      className="flex flex-wrap items-center gap-2 rounded-lg border border-violet-200 bg-violet-50/60 px-3 py-2 text-[13px] dark:border-violet-900 dark:bg-violet-950/30"
    >
      <span className="flex-1 font-medium">All PRs merged — mark done?</span>
      <Button
        variant="secondary"
        disabled={dismiss.isPending}
        onClick={() => dismiss.mutate(task.id)}
      >
        Not yet
      </Button>
      <Button variant="primary" onClick={onDone}>
        Mark done
      </Button>
    </div>
  )
}

/** "Remove the worktrees of 2 steps and 1 merged branch?" (TSK-FR-14, M3-D34). */
export function CleanupDialog({ task, onClose }: { task: Task; onClose: () => void }) {
  const clean = useCleanUp()
  const steps = task.steps.filter((s) => s.run_ids.length > 0).length
  const branches = task.cleanup_branches
  return (
    <Dialog title="Clean up this task?" onClose={onClose}>
      <div className="space-y-3 text-[13px]">
        <p>
          Remove the worktrees of {steps} {steps === 1 ? 'step' : 'steps'}
          {branches.length > 0
            ? ` and ${branches.length} merged ${branches.length === 1 ? 'branch' : 'branches'}`
            : ''}
          ? Branches whose PR isn&apos;t merged stay.
        </p>
        {branches.length > 0 && (
          <ul aria-label="Branches to delete" className="space-y-0.5 font-mono text-xs">
            {branches.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
        )}
        {clean.isError && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400">
            {clean.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Keep
          </Button>
          <Button
            variant="primary"
            disabled={clean.isPending}
            onClick={() => clean.mutate(task.id, { onSuccess: onClose })}
          >
            Remove
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

/** Whether a task left Done/Cancelled with things to clean up. */
export function needsCleanup(task: Task): boolean {
  return (
    (task.status === 'done' || task.status === 'cancelled') &&
    !task.cleaned_up_at &&
    task.steps.some((s) => s.run_ids.length > 0)
  )
}
