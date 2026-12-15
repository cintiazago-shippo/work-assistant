import { CheckCircle2, FileCode2, Loader2, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { ApiError } from '@/shared/api/client'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import {
  type ContextDoc,
  type Plan,
  type Task,
  useApprovePlan,
  useCancelRun,
  usePlanTask,
  useRunLog,
  useTaskRuns,
} from './api'
import { chosenIds, ContextPicker } from './ContextPicker'
import { ago } from './format'
import { PlanEditor } from './PlanEditor'
import { Ticket } from './TaskTabs'

const SECTION = 'text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'

function errorText(error: Error | null): string | null {
  if (!error) return null
  if (error instanceof ApiError && error.problem.status === 412) {
    return 'The task changed elsewhere — it has been reloaded, try again.'
  }
  return error.message
}

/** The Plan tab (TSK-FR-03): plan the task, follow the planner, then read, edit, approve. */
export function PlanTab({ task }: { task: Task }) {
  const [params, setParams] = useSearchParams()
  // Context documents left out of the next run (M3-D20); the rest are ticked.
  const [unticked, setUnticked] = useState<Set<string>>(() => new Set())
  const picker = { unticked, setUnticked }
  const editing = params.has('edit') && !!task.plan && !task.planner_run_id
  const setEditing = (on: boolean) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (on) next.set('edit', '1')
        else next.delete('edit')
        return next
      },
      { replace: true },
    )

  return (
    <div className="space-y-5">
      {task.planner_run_id && <PlannerRunning task={task} runId={task.planner_run_id} />}
      {task.planning_error && !task.planner_run_id && (
        <p
          role="alert"
          className="rounded-lg bg-red-50 px-3 py-2 text-red-700 dark:bg-red-950 dark:text-red-300"
        >
          The last planner run gave no plan: {task.planning_error}
        </p>
      )}
      {!task.plan && !task.planner_run_id && <StartPlanning task={task} picker={picker} />}
      {task.plan &&
        (editing ? (
          <PlanEditor task={task} plan={task.plan} onDone={() => setEditing(false)} />
        ) : (
          <PlanView task={task} plan={task.plan} onEdit={() => setEditing(true)} picker={picker} />
        ))}
      {task.plan ? (
        <details className="group">
          <summary className={cn(SECTION, 'cursor-pointer select-none')}>The ticket</summary>
          <div className="pt-2">
            <Ticket task={task} />
          </div>
        </details>
      ) : (
        <section className="space-y-2">
          <h3 className={SECTION}>Ticket</h3>
          <Ticket task={task} />
        </section>
      )}
    </div>
  )
}

interface Picker {
  unticked: Set<string>
  setUnticked: (unticked: Set<string>) => void
}

/** A link that couldn't be read when the run started (M3-D22): which of mine it names. */
function unreadable(task: Task, error: Error | null): ContextDoc[] {
  if (!(error instanceof ApiError) || error.problem.code !== 'CONTEXT_UNREADABLE') return []
  const detail = error.problem.detail ?? ''
  return (task.context ?? []).filter((d) => detail.includes(d.title))
}

/** "The planner didn't start: 1 ticked document can't be read now" + Untick and plan. */
function UnreadableAlert({
  task,
  error,
  onRetry,
  onUntick,
}: {
  task: Task
  error: Error | null
  onRetry: () => void
  onUntick: (docs: ContextDoc[]) => void
}) {
  const docs = unreadable(task, error)
  if (!(error instanceof ApiError) || error.problem.code !== 'CONTEXT_UNREADABLE') return null
  return (
    <div
      role="alert"
      className="space-y-2 rounded-lg border border-red-200 bg-red-50 p-3 text-[13px] dark:border-red-900 dark:bg-red-950"
    >
      <p className="font-semibold text-red-800 dark:text-red-300">
        The planner didn't start: {docs.length || 'a'} ticked document
        {docs.length === 1 || !docs.length ? '' : 's'} can't be read now
      </p>
      <p className="text-red-700 dark:text-red-300">{error.problem.detail}</p>
      <div className="flex gap-2">
        {docs.length > 0 && <Button onClick={() => onUntick(docs)}>Untick and plan</Button>}
        <Button variant="ghost" onClick={onRetry}>
          Try again
        </Button>
      </div>
    </div>
  )
}

function StartPlanning({ task, picker }: { task: Task; picker: Picker }) {
  const plan = usePlanTask()
  const noRepos = task.repos.length === 0
  const docs = task.context ?? []
  const start = (unticked: Set<string>) =>
    plan.mutate({ task, contextIds: chosenIds(docs, unticked) })
  const contextError =
    unreadable(task, plan.error).length > 0 ||
    (plan.error instanceof ApiError && plan.error.problem.code === 'CONTEXT_UNREADABLE')
  return (
    <div className="flex flex-col items-start gap-3 rounded-lg border border-dashed border-zinc-300 p-4 dark:border-zinc-700">
      <p className="text-zinc-600 dark:text-zinc-300">
        The planner reads the ticket,{' '}
        {noRepos ? 'the repos' : task.repos.map((r) => r.name).join(', ')} (read-only) and the
        context you choose, then proposes small steps, one draft PR each. You edit and approve the
        plan.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="primary"
          disabled={noRepos || plan.isPending}
          onClick={() => start(picker.unticked)}
        >
          <Sparkles className="size-3.5" aria-hidden />
          {plan.isPending && docs.length ? 'Reading the context…' : 'Plan this task'}
        </Button>
        <ContextPicker
          taskId={task.id}
          docs={docs}
          unticked={picker.unticked}
          onChange={picker.setUnticked}
        />
        {noRepos && (
          <Link
            to="?repos=1"
            className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
          >
            Pick a repo first
          </Link>
        )}
      </div>
      <UnreadableAlert
        task={task}
        error={plan.error}
        onRetry={() => start(picker.unticked)}
        onUntick={(bad) => {
          const next = new Set([...picker.unticked, ...bad.map((d) => d.id)])
          picker.setUnticked(next)
          start(next)
        }}
      />
      {plan.isError && !contextError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {plan.error.message}
        </p>
      )}
    </div>
  )
}

/** "Planner running · 2 min · $0.31", the last lines of its log, Cancel. */
function PlannerRunning({ task, runId }: { task: Task; runId: string }) {
  const runs = useTaskRuns([runId])
  const log = useRunLog(runId)
  const cancel = useCancelRun()
  const run = runs.data?.[0]
  const lines = (log.data?.items ?? [])
    .flatMap((line) => {
      const p = line.payload as Record<string, unknown>
      if (line.kind === 'message' && typeof p['text'] === 'string') return [String(p['text'])]
      if (line.kind === 'tool_call') {
        const input = (p['input'] ?? {}) as Record<string, unknown>
        const what = input['command'] ?? input['file_path'] ?? input['pattern'] ?? ''
        return [`› ${String(p['tool'])} ${String(what)}`.trim()]
      }
      return []
    })
    .filter((text) => !text.startsWith('Instructions:'))
    .slice(-6)

  return (
    <section
      aria-label="Planner"
      className="space-y-2 rounded-lg border border-indigo-200 bg-indigo-50/50 p-3 dark:border-indigo-900 dark:bg-indigo-950/30"
    >
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <Loader2 className="size-4 animate-spin text-indigo-600" aria-hidden />
        <span className="font-medium">{task.plan ? 'Re-planning' : 'Planner running'}</span>
        {run && (
          <span className="text-zinc-500">
            {`${run.started_at ? `started ${ago(run.started_at)}` : 'waiting for a free slot'} · $${run.cost_usd.toFixed(2)} of $${run.max_cost_usd.toFixed(0)}`}
          </span>
        )}
        <span className="flex-1" />
        <Link
          to={`/agents?run=${runId}`}
          className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
        >
          Open the run
        </Link>
        <Button variant="ghost" onClick={() => cancel.mutate(runId)} disabled={cancel.isPending}>
          Cancel
        </Button>
      </div>
      {lines.length > 0 && (
        <ol
          aria-label="Planner log"
          className="space-y-0.5 font-mono text-xs text-zinc-600 dark:text-zinc-400"
        >
          {lines.map((text, i) => (
            <li key={i} className="truncate">
              {text}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function PlanView({
  task,
  plan,
  onEdit,
  picker,
}: {
  task: Task
  plan: Plan
  onEdit: () => void
  picker: Picker
}) {
  const approve = useApprovePlan()
  const replan = usePlanTask()
  const [notes, setNotes] = useState<string | null>(null)
  const repoName = (path: string) => task.repos.find((r) => r.path === path)?.name ?? path
  const busy = !!task.planner_run_id
  // Once a step has started the plan is fixed (S3.5).
  const locked = task.steps.length > 0
  const lockedWhy = locked ? 'A step has started: the plan can no longer change' : undefined

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        {plan.approved_at ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300">
            <CheckCircle2 className="size-3.5" aria-hidden />
            Approved · {ago(plan.approved_at)}
          </span>
        ) : (
          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-300">
            Waiting for your approval
          </span>
        )}
        <span className="text-xs text-zinc-500">
          Version {plan.version} · {plan.source === 'me' ? 'edited by you' : 'by the planner'} ·{' '}
          {ago(plan.created_at)}
        </span>
        <span className="flex-1" />
        <Button onClick={onEdit} disabled={busy || locked} title={lockedWhy}>
          Edit
        </Button>
        <Button
          variant="ghost"
          onClick={() => setNotes('')}
          disabled={busy || locked || notes !== null}
          title={lockedWhy}
        >
          Re-plan with my notes
        </Button>
        {!plan.approved_at && (
          <Button
            variant="primary"
            onClick={() => approve.mutate(task)}
            disabled={busy || approve.isPending}
          >
            Approve plan
          </Button>
        )}
      </div>
      {errorText(approve.error) && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {errorText(approve.error)}
        </p>
      )}

      {notes !== null && (
        <form
          aria-label="Re-plan"
          onSubmit={(event) => {
            event.preventDefault()
            if (!notes.trim()) return
            replan.mutate(
              { task, notes, contextIds: chosenIds(task.context ?? [], picker.unticked) },
              { onSuccess: () => setNotes(null) },
            )
          }}
          className="space-y-2 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800"
        >
          <label className="block space-y-1">
            <span className="text-xs font-medium text-zinc-600 dark:text-zinc-400">
              What should the planner change? It gets the current plan too.
            </span>
            <textarea
              autoFocus
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full rounded-md border border-zinc-300 bg-transparent px-2.5 py-1.5 outline-none focus:border-indigo-500 dark:border-zinc-700"
            />
          </label>
          <ContextPicker
            taskId={task.id}
            docs={task.context ?? []}
            unticked={picker.unticked}
            onChange={picker.setUnticked}
          />
          <UnreadableAlert
            task={task}
            error={replan.error}
            onRetry={() =>
              replan.mutate({
                task,
                notes,
                contextIds: chosenIds(task.context ?? [], picker.unticked),
              })
            }
            onUntick={(bad) => {
              const next = new Set([...picker.unticked, ...bad.map((d) => d.id)])
              picker.setUnticked(next)
              replan.mutate({ task, notes, contextIds: chosenIds(task.context ?? [], next) })
            }}
          />
          {replan.isError &&
            !(
              replan.error instanceof ApiError && replan.error.problem.code === 'CONTEXT_UNREADABLE'
            ) && (
              <p role="alert" className="text-xs text-red-600 dark:text-red-400">
                {replan.error.message}
              </p>
            )}
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={!notes.trim() || replan.isPending}>
              Re-plan
            </Button>
            <Button variant="ghost" onClick={() => setNotes(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}

      {plan.summary && <p className="text-[13px] leading-relaxed">{plan.summary}</p>}

      <section className="space-y-2">
        <h3 className={SECTION}>Steps · one draft PR each</h3>
        <ol aria-label="Plan steps" className="space-y-2">
          {plan.steps.map((step) => (
            <li
              key={step.n}
              aria-label={`Step ${step.n}: ${step.title}`}
              className="space-y-1.5 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800"
            >
              <div className="flex items-start gap-2.5">
                <span className="mt-px flex size-5 shrink-0 items-center justify-center rounded-full bg-zinc-100 text-[11px] font-semibold dark:bg-zinc-800">
                  {step.n}
                </span>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{step.title}</span>
                    <span className="rounded border border-zinc-200 px-1.5 font-mono text-[11px] text-zinc-600 dark:border-zinc-700 dark:text-zinc-400">
                      {repoName(step.repo_path)}
                    </span>
                  </div>
                  {step.description_md && (
                    <p className="text-[13px] whitespace-pre-wrap text-zinc-600 dark:text-zinc-300">
                      {step.description_md}
                    </p>
                  )}
                  {step.acceptance_criteria.length > 0 && (
                    <ul
                      aria-label="Done when"
                      className="space-y-0.5 text-xs text-zinc-600 dark:text-zinc-400"
                    >
                      {step.acceptance_criteria.map((c) => (
                        <li key={c} className="flex gap-1.5">
                          <span aria-hidden>☐</span>
                          {c}
                        </li>
                      ))}
                    </ul>
                  )}
                  {step.files.length > 0 && (
                    <p className="flex flex-wrap items-center gap-1 text-[11px] text-zinc-500">
                      <FileCode2 className="size-3" aria-hidden />
                      {step.files.map((f) => (
                        <code key={f} className="rounded bg-zinc-100 px-1 dark:bg-zinc-800">
                          {f}
                        </code>
                      ))}
                    </p>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ol>
      </section>

      {plan.acceptance_criteria.length > 0 && (
        <section className="space-y-1.5">
          <h3 className={SECTION}>Acceptance criteria</h3>
          <ul className="space-y-0.5">
            {plan.acceptance_criteria.map((c) => (
              <li key={c} className="flex gap-1.5">
                <span aria-hidden className="text-zinc-400">
                  ☐
                </span>
                {c}
              </li>
            ))}
          </ul>
        </section>
      )}
      {plan.risks.length > 0 && (
        <section className="space-y-1.5">
          <h3 className={SECTION}>Risks</h3>
          <ul className="list-disc space-y-0.5 pl-5">
            {plan.risks.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </section>
      )}
      {plan.spec_md && (
        <details>
          <summary className={cn(SECTION, 'cursor-pointer select-none')}>Approach (spec)</summary>
          <div className="mt-2 rounded-lg bg-zinc-50 p-3 text-[13px] whitespace-pre-wrap dark:bg-zinc-900/50">
            {plan.spec_md}
          </div>
        </details>
      )}
    </div>
  )
}
