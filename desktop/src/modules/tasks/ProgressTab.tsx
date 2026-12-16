import { Check, GitBranch, ListChecks, Loader2, Send } from 'lucide-react'
import {
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from 'react'
import { Link } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { DetailsPanel } from '@/shared/ui/DetailsPanel'

import {
  type Approval,
  type PlanStep,
  type StepRun,
  type StepStatus,
  type Task,
  type TaskRun,
  useAnswerApproval,
  useCancelRun,
  useFollowUp,
  useRunLog,
  useStartAllSteps,
  useStartStep,
  useStopSteps,
  useTaskRuns,
  useTickCriterion,
} from './api'
import { chosenIds, ContextPicker } from './ContextPicker'
import { StepPr } from './PrCard'
import { CleanupDialog, needsCleanup, PrSyncBar } from './PrStatus'
import { duration, STEP_STATUS } from './format'

const SECTION = 'text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'

/** A step's state, with the queue of *Start all* (M3-D24) for steps that haven't run. */
function statusOf(task: Task, n: number): StepStatus {
  const run = task.steps.find((s) => s.n === n)
  if (run) return run.status
  return task.step_queue.includes(n) ? 'queued' : 'not_started'
}

/** The earlier step in the same repo that must be done first (M3-D2), if it isn't. */
function waitsFor(task: Task, step: PlanStep): PlanStep | null {
  const steps = task.plan?.steps ?? []
  const earlier = steps.filter((s) => s.n < step.n && s.repo_path === step.repo_path).at(-1)
  if (!earlier) return null
  return statusOf(task, earlier.n) === 'done' ? null : earlier
}

const ACTIVE: StepStatus[] = ['running', 'waiting']

/**
 * The Progress tab (TSK-FR-05, S3.5): the plan's steps on their stacked branches, the
 * acceptance checklist, and — in the right panel — the selected step's live log, its
 * approvals and a follow-up box.
 */
export function ProgressTab({ task }: { task: Task }) {
  const plan = task.plan
  const [unticked, setUnticked] = useState<Set<string>>(new Set())
  const running = task.steps.find((s) => ACTIVE.includes(s.status))
  const [picked, setPicked] = useState<number | null>(null)
  const selected = picked ?? running?.n ?? task.steps.at(-1)?.n ?? null

  if (!plan) {
    return (
      <Empty
        title="No plan yet"
        text="Plan this task first: its steps appear here once you approve the plan."
        task={task}
      />
    )
  }
  if (!plan.approved_at) {
    return (
      <Empty
        title="Approve the plan to start"
        text="Each step then runs in its own branch, stacked on the step before it."
        task={task}
      />
    )
  }
  const contextIds = chosenIds(task.context, unticked)
  const selectedStep = plan.steps.find((s) => s.n === selected) ?? null
  const selectedRun = task.steps.find((s) => s.n === selected) ?? null

  return (
    <div className="space-y-6">
      <PrSyncBar task={task} />
      {needsCleanup(task) && <CleanupPrompt task={task} />}
      <Steps
        task={task}
        selected={selected}
        onSelect={setPicked}
        contextIds={contextIds}
        picker={
          <ContextPicker
            taskId={task.id}
            docs={task.context}
            unticked={unticked}
            onChange={setUnticked}
          />
        }
      />
      <Checklist task={task} />
      {selectedStep && selectedRun?.run_id && (
        <DetailsPanel>
          <StepPanel
            key={selectedRun.run_id}
            task={task}
            step={selectedStep}
            run={selectedRun}
            contextIds={contextIds}
          />
        </DetailsPanel>
      )}
    </div>
  )
}

function CleanupPrompt({ task }: { task: Task }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-zinc-200 px-3 py-2 text-xs text-zinc-600 dark:border-zinc-800 dark:text-zinc-400">
      <span className="flex-1">This task is {task.status}: its worktrees are still on disk.</span>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        Clean up
      </Button>
      {open && <CleanupDialog task={task} onClose={() => setOpen(false)} />}
    </div>
  )
}

function Empty({ title, text, task }: { title: string; text: string; task: Task }) {
  return (
    <div className="flex flex-col items-center gap-2 py-12 text-center text-zinc-500">
      <ListChecks className="size-6" aria-hidden />
      <p className="font-medium text-zinc-700 dark:text-zinc-300">{title}</p>
      <p className="max-w-sm text-xs">{text}</p>
      <Link
        to={`/tasks/${task.id}`}
        className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
      >
        Go to the plan
      </Link>
    </div>
  )
}

// ----------------------------------------------------------------------------- steps

function Steps({
  task,
  selected,
  onSelect,
  contextIds,
  picker,
}: {
  task: Task
  selected: number | null
  onSelect: (n: number) => void
  contextIds: string[] | undefined
  picker: ReactNode
}) {
  const steps = task.plan?.steps ?? []
  const startAll = useStartAllSteps()
  const stop = useStopSteps()
  const list = useRef<HTMLOListElement>(null)
  const anyRunning = task.steps.some((s) => ACTIVE.includes(s.status))
  const remaining = steps.filter((s) => statusOf(task, s.n) !== 'done')
  const started = task.steps.length > 0

  const move = (event: KeyboardEvent<HTMLOListElement>) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const buttons = [...(list.current?.querySelectorAll<HTMLButtonElement>('[data-step]') ?? [])]
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement)
    const next = buttons[at + (event.key === 'ArrowDown' ? 1 : -1)]
    if (next) {
      event.preventDefault()
      next.focus()
    }
  }

  return (
    <section aria-label="Plan steps" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className={cn(SECTION, 'flex-1')}>Plan steps · stacked branches</h3>
        {picker}
        {task.step_queue.length > 0 ? (
          <Button
            variant="secondary"
            onClick={() => stop.mutate(task.id)}
            disabled={stop.isPending}
          >
            Stop after this step
          </Button>
        ) : (
          remaining.length > 0 && (
            <Button
              variant="secondary"
              disabled={anyRunning || startAll.isPending}
              title={anyRunning ? 'A step is running: wait for it' : undefined}
              onClick={() => startAll.mutate({ taskId: task.id, contextIds })}
            >
              {started ? 'Start remaining' : 'Start all'}
            </Button>
          )
        )}
      </div>
      {(startAll.isError || stop.isError) && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {(startAll.error ?? stop.error)?.message}
        </p>
      )}
      <ol ref={list} className="space-y-2" onKeyDown={move}>
        {steps.map((step) => (
          <StepCard
            key={step.n}
            task={task}
            step={step}
            run={task.steps.find((s) => s.n === step.n) ?? null}
            selected={selected === step.n}
            onSelect={() => onSelect(step.n)}
            contextIds={contextIds}
          />
        ))}
      </ol>
    </section>
  )
}

function StepCard({
  task,
  step,
  run,
  selected,
  onSelect,
  contextIds,
}: {
  task: Task
  step: PlanStep
  run: StepRun | null
  selected: boolean
  onSelect: () => void
  contextIds: string[] | undefined
}) {
  const status = statusOf(task, step.n)
  const start = useStartStep()
  const cancel = useCancelRun()
  const blocker = waitsFor(task, step)
  const repo = task.repos.find((r) => r.path === step.repo_path)
  const base = repo?.base_branch ?? 'base'
  const active = ACTIVE.includes(status)
  const queued = status === 'queued'

  const line = run?.reason
    ? run.reason
    : run?.summary
      ? run.summary
      : blocker
        ? `Starts from step ${blocker.n} once it's done`
        : queued
          ? 'Starts when the step before it is done'
          : active
            ? 'Working…'
            : null
  const target = run?.start_point ?? (blocker ? `step ${blocker.n} branch` : base)

  return (
    <li
      aria-label={`Step ${step.n}`}
      className={cn(
        'rounded-lg border p-3',
        selected
          ? 'border-indigo-300 ring-1 ring-indigo-200 dark:border-indigo-700 dark:ring-indigo-900'
          : 'border-zinc-200 dark:border-zinc-800',
        status === 'waiting' && 'border-amber-300 dark:border-amber-800',
      )}
    >
      <div className="flex items-start gap-3">
        <span
          className={cn(
            'mt-0.5 grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold',
            status === 'done'
              ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300'
              : 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
          )}
          aria-hidden
        >
          {status === 'done' ? <Check className="size-3.5" /> : step.n}
        </span>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-step={step.n}
              onClick={onSelect}
              disabled={!run?.run_id}
              aria-pressed={selected}
              title={run?.run_id ? 'Show its log in the right panel' : undefined}
              className="text-left text-[13px] font-semibold enabled:hover:underline disabled:cursor-default"
            >
              {step.title}
            </button>
            <span
              className={cn(
                'rounded px-1.5 py-0.5 text-[11px] font-medium',
                STEP_STATUS[status].badge,
              )}
            >
              {active && status === 'running' && (
                <Loader2 className="mr-1 inline size-3 animate-spin" aria-hidden />
              )}
              {STEP_STATUS[status].label}
            </span>
            <span className="flex-1" />
            {run?.started_at && (
              <span className="text-xs text-zinc-500">
                {duration(run.started_at, active ? null : run.finished_at)} · $
                {run.cost_usd.toFixed(2)}
              </span>
            )}
          </div>
          <p className="flex items-center gap-1 font-mono text-xs text-zinc-500">
            <GitBranch className="size-3 shrink-0" aria-hidden />
            <span className="truncate">
              {run?.branch ?? `wa/…-${step.n}-…`} → {target}
            </span>
            {repo && task.repos.length > 1 && <span className="font-sans">· {repo.name}</span>}
          </p>
          {line && (
            <p
              className={cn(
                'line-clamp-2 text-xs',
                status === 'failed'
                  ? 'text-red-600 dark:text-red-400'
                  : 'text-zinc-600 dark:text-zinc-400',
              )}
            >
              {line}
            </p>
          )}
          {start.isError && (
            <p role="alert" className="text-xs text-red-600 dark:text-red-400">
              {start.error.message}
            </p>
          )}
          {run && <StepPr task={task} run={run} contextIds={contextIds} />}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {active && run?.run_id ? (
            <Button
              variant="ghost"
              onClick={() => cancel.mutate(run.run_id ?? '')}
              disabled={cancel.isPending}
            >
              Cancel
            </Button>
          ) : (
            !queued &&
            status !== 'done' && (
              <Button
                variant={run ? 'secondary' : 'primary'}
                disabled={!!blocker || start.isPending}
                title={blocker ? `Step ${blocker.n} isn't done yet` : undefined}
                onClick={() => start.mutate({ taskId: task.id, n: step.n, contextIds })}
              >
                {run ? 'Run again' : 'Start'}
              </Button>
            )
          )}
        </div>
      </div>
    </li>
  )
}

// ----------------------------------------------------------------------------- checklist

function Checklist({ task }: { task: Task }) {
  const tick = useTickCriterion()
  const criteria = task.plan?.acceptance_criteria ?? []
  if (criteria.length === 0) return null
  const checked = new Set(task.plan?.checked ?? [])
  return (
    <section aria-label="Acceptance criteria" className="space-y-2">
      <h3 className={SECTION}>Acceptance criteria</h3>
      <ul className="space-y-1.5">
        {criteria.map((text, index) => (
          <li key={index}>
            <label className="flex items-start gap-2 text-[13px]">
              <input
                type="checkbox"
                className="mt-0.5 size-4 accent-indigo-600"
                checked={checked.has(index)}
                onChange={(e) => tick.mutate({ taskId: task.id, index, checked: e.target.checked })}
              />
              <span className={cn(checked.has(index) && 'text-zinc-500')}>{text}</span>
            </label>
          </li>
        ))}
      </ul>
    </section>
  )
}

// ----------------------------------------------------------------------------- right panel

/** The lines worth reading live: messages, tool calls, failures (not the full log). */
function logLines(items: { kind: string; payload: unknown }[]): string[] {
  return items.flatMap((line) => {
    const p = line.payload as Record<string, unknown>
    if (line.kind === 'message' && typeof p['text'] === 'string') {
      return String(p['text']).startsWith('Instructions:') ? [] : [String(p['text'])]
    }
    if (line.kind === 'user_message' && typeof p['text'] === 'string') {
      return [`You: ${String(p['text'])}`]
    }
    if (line.kind === 'tool_call') {
      const input = (p['input'] ?? {}) as Record<string, unknown>
      const what = input['command'] ?? input['file_path'] ?? input['pattern'] ?? ''
      return [`› ${String(p['tool'])} ${String(what)}`.trim()]
    }
    if (line.kind === 'error' && typeof p['message'] === 'string') return [`! ${p['message']}`]
    return []
  })
}

function StepPanel({
  task,
  step,
  run,
  contextIds,
}: {
  task: Task
  step: PlanStep
  run: StepRun
  contextIds: string[] | undefined
}) {
  const runId = run.run_id ?? ''
  const runs = useTaskRuns([runId])
  const log = useRunLog(runId)
  const agent: TaskRun | undefined = runs.data?.[0]
  const lines = logLines(log.data?.items ?? []).slice(-40)
  const end = useRef<HTMLLIElement>(null)
  const pending = (agent?.approvals ?? []).filter((a) => a.decision === null)
  const active = ACTIVE.includes(run.status)

  useEffect(() => {
    // A statement, not an expression: newer Chromium returns a Promise from scroll methods,
    // and React would take it for the effect's cleanup.
    void end.current?.scrollIntoView?.({ block: 'end' })
  }, [lines.length])

  return (
    <section aria-label={`Step ${step.n} agent`} className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center gap-2 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
        <span
          className={cn(
            'size-2 rounded-full',
            run.status === 'waiting'
              ? 'bg-amber-500'
              : active
                ? 'bg-indigo-500'
                : run.status === 'done'
                  ? 'bg-emerald-500'
                  : 'bg-zinc-400',
          )}
          aria-hidden
        />
        <span className="flex-1 truncate text-[13px] font-semibold">
          Step {step.n} · implementer
        </span>
        {agent && (
          <span className="text-xs text-zinc-500">
            ${agent.cost_usd.toFixed(2)} of ${agent.max_cost_usd.toFixed(0)}
          </span>
        )}
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3">
        {lines.length === 0 ? (
          <p className="text-xs text-zinc-500">{active ? 'Starting…' : 'Nothing in its log.'}</p>
        ) : (
          <ol aria-label="Agent log" className="space-y-1 text-xs">
            {lines.map((text, i) => (
              <li
                key={i}
                ref={i === lines.length - 1 ? end : undefined}
                className={cn(
                  'break-words',
                  text.startsWith('›') && 'font-mono text-zinc-600 dark:text-zinc-400',
                  text.startsWith('You:') && 'text-indigo-700 dark:text-indigo-300',
                )}
              >
                {text}
              </li>
            ))}
          </ol>
        )}
        {pending.map((approval) => (
          <ApprovalCard key={approval.id} runId={runId} approval={approval} />
        ))}
        <Link
          to={`/agents?run=${runId}`}
          className="block text-xs text-indigo-600 hover:underline dark:text-indigo-400"
        >
          Open the full run
        </Link>
      </div>
      <FollowUp task={task} step={step} active={active} contextIds={contextIds} />
    </section>
  )
}

function ApprovalCard({ runId, approval }: { runId: string; approval: Approval }) {
  const answer = useAnswerApproval()
  const reply = (approved: boolean) => answer.mutate({ runId, approvalId: approval.id, approved })
  return (
    <div
      role="group"
      aria-label={`Approval: ${approval.action}`}
      className="space-y-2 rounded-lg border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-800 dark:bg-amber-950/30"
    >
      <p className="text-xs font-semibold text-amber-800 dark:text-amber-300">
        Waiting for you · {approval.action}
      </p>
      <pre className="max-h-40 overflow-auto rounded bg-white/70 p-2 text-[11px] whitespace-pre-wrap dark:bg-zinc-900/60">
        {approval.detail}
      </pre>
      {answer.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {answer.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={() => reply(false)} disabled={answer.isPending}>
          Deny
        </Button>
        <Button variant="primary" onClick={() => reply(true)} disabled={answer.isPending}>
          Approve
        </Button>
      </div>
    </div>
  )
}

/** Enter sends: to the running agent, or a finished step continues (M3-D25). */
function FollowUp({
  task,
  step,
  active,
  contextIds,
}: {
  task: Task
  step: PlanStep
  active: boolean
  contextIds: string[] | undefined
}) {
  const follow = useFollowUp()
  const [text, setText] = useState('')
  const send = (event: FormEvent) => {
    event.preventDefault()
    const value = text.trim()
    if (!value) return
    follow.mutate(
      { taskId: task.id, n: step.n, text: value, contextIds: active ? undefined : contextIds },
      { onSuccess: () => setText('') },
    )
  }
  return (
    <form onSubmit={send} className="space-y-1 border-t border-zinc-200 p-3 dark:border-zinc-800">
      <div className="flex gap-2">
        <input
          aria-label="Follow-up"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={
            active ? 'Follow-up: also handle the empty cache…' : 'Continue this step: also…'
          }
          className="h-8 min-w-0 flex-1 rounded-md border border-zinc-300 bg-transparent px-2.5 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700"
        />
        <Button
          type="submit"
          variant="primary"
          aria-label="Send follow-up"
          disabled={!text.trim() || follow.isPending}
          className="px-2"
        >
          <Send className="size-4" aria-hidden />
        </Button>
      </div>
      {follow.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {follow.error.message}
        </p>
      )}
    </form>
  )
}
