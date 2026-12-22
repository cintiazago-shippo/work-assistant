import { ArrowUpRight, GitBranch } from 'lucide-react'
import { type KeyboardEvent, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { Dialog } from '@/shared/ui/Dialog'
import { type Tab, Tabs } from '@/shared/ui/Tabs'

import { type Task, useChangeStatus, useEditTask, useOriginLabel, useTask } from './api'
import { ago, duration } from './format'
import { MoveMenu } from './MoveMenu'
import { RepoPicker } from './RepoPicker'
import { ContextTab } from './ContextTab'
import { PlanTab } from './PlanTab'
import { ProgressTab } from './ProgressTab'
import { CleanupDialog, DoneHint } from './PrStatus'
import { AgentsTab, NotesTab, OutcomesTab } from './TaskTabs'

type TabId = 'plan' | 'progress' | 'agents' | 'outcomes' | 'context' | 'notes'
const TAB_IDS: TabId[] = ['plan', 'progress', 'agents', 'outcomes', 'context', 'notes']

/** A task (F3 UI): header, then Plan · Progress · Agents · Outcomes · Notes (M3-D14). */
export function TaskDetail() {
  const { taskId = '' } = useParams()
  const task = useTask(taskId)

  if (task.isPending) return <p className="py-6 text-zinc-500">Loading…</p>
  if (task.isError) {
    return (
      <div role="alert" className="space-y-2 py-6">
        <p className="text-red-600 dark:text-red-400">
          Could not load this task: {task.error.message}
        </p>
        <Link to="/tasks" className="text-indigo-600 hover:underline">
          Back to the board
        </Link>
      </div>
    )
  }
  return <Loaded task={task.data} />
}

function Loaded({ task }: { task: Task }) {
  const [params, setParams] = useSearchParams()
  const tab = TAB_IDS.find((t) => t === params.get('tab')) ?? 'plan'
  const picking = params.has('repos')
  const move = useChangeStatus()
  const [moveError, setMoveError] = useState<string | null>(null)
  // Done or cancelled from here: ask about the worktrees (TSK-FR-14, M3-D34).
  const [cleanup, setCleanup] = useState(false)
  const moveTo = (status: Task['status']) => {
    setMoveError(null)
    move.mutate(
      { task, status },
      {
        onError: (e) => setMoveError(e.message),
        onSuccess: (moved) => {
          if (
            (status === 'done' || status === 'cancelled') &&
            !moved.cleaned_up_at &&
            moved.steps.some((s) => s.run_ids.length > 0)
          )
            setCleanup(true)
        },
      },
    )
  }

  const update = (key: string, value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value === null) next.delete(key)
        else next.set(key, value)
        return next
      },
      { replace: true },
    )

  const tabs: Tab<TabId>[] = [
    { id: 'plan', label: 'Plan' },
    { id: 'progress', label: 'Progress' },
    {
      id: 'agents',
      label: 'Agents',
      badge: task.active_run_ids.length || undefined,
    },
    { id: 'outcomes', label: 'Outcomes', badge: task.outcomes.length || undefined },
    { id: 'context', label: 'Context', badge: task.context?.length || undefined },
    { id: 'notes', label: 'Notes' },
  ]

  return (
    <div className="mx-auto max-w-4xl space-y-5 py-5">
      <header className="space-y-2">
        <nav aria-label="Breadcrumb" className="text-xs text-zinc-500">
          <Link to="/tasks" className="hover:underline">
            Tasks
          </Link>
          <span className="px-1.5">/</span>
          <span>{task.jira?.key ?? 'Manual task'}</span>
        </nav>
        <div className="flex flex-wrap items-center gap-3">
          <Title task={task} />
          <MoveMenu task={task} variant="badge" onMove={moveTo} />
        </div>
        <DoneHint task={task} onDone={() => moveTo('done')} />
        {cleanup && <CleanupDialog task={task} onClose={() => setCleanup(false)} />}
        {moveError && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400">
            {moveError}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-500">
          <OriginLink task={task} />
          {task.jira && (
            <a
              href={task.jira.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 text-zinc-700 hover:underline dark:text-zinc-300"
            >
              {task.jira.key} in Jira
              <ArrowUpRight className="size-3" aria-hidden />
            </a>
          )}
          <span className="inline-flex flex-wrap items-center gap-1.5">
            <GitBranch className="size-3.5" aria-hidden />
            {task.repos.length === 0
              ? 'No repos'
              : task.repos.map((r) => (
                  <span key={r.path} title={r.path}>
                    <span className="font-mono text-zinc-700 dark:text-zinc-300">{r.name}</span>
                    {' · base '}
                    <span className="font-mono">{r.base_branch}</span>
                  </span>
                ))}
            <button
              type="button"
              onClick={() => update('repos', '1')}
              className="text-indigo-600 hover:underline dark:text-indigo-400"
            >
              {task.repos.length === 0 ? 'Pick repos' : 'Change repos'}
            </button>
          </span>
          <StepTotals task={task} />
          <span>Created {ago(task.created_at)}</span>
          <span>Updated {ago(task.updated_at)}</span>
        </div>
      </header>

      <Tabs
        label="Task"
        tabs={tabs}
        value={tab}
        onChange={(t) => update('tab', t === 'plan' ? null : t)}
      >
        {tab === 'plan' && <PlanTab task={task} />}
        {tab === 'progress' && <ProgressTab task={task} />}
        {tab === 'agents' && <AgentsTab task={task} />}
        {tab === 'outcomes' && <OutcomesTab task={task} />}
        {tab === 'context' && <ContextTab task={task} />}
        {tab === 'notes' && <NotesTab key={task.id} task={task} />}
      </Tabs>

      {picking && (
        <Dialog
          title="Repos for this task"
          onClose={() => update('repos', null)}
          className="max-w-2xl"
        >
          <RepoPicker
            task={task}
            onCancel={() => update('repos', null)}
            onSaved={() => update('repos', null)}
          />
        </Dialog>
      )}
    </div>
  )
}

/** Click to edit; Enter saves, Esc cancels. */
function Title({ task }: { task: Task }) {
  const edit = useEditTask()
  const [draft, setDraft] = useState<string | null>(null)

  if (draft === null) {
    return (
      <h2 className="text-lg font-semibold">
        <button
          type="button"
          title="Edit title"
          onClick={() => setDraft(task.title)}
          className="rounded text-left hover:bg-zinc-100 dark:hover:bg-zinc-900"
        >
          {task.title}
        </button>
      </h2>
    )
  }
  const save = () => {
    const title = draft.trim()
    if (!title || title === task.title) return setDraft(null)
    edit.mutate({ task, title }, { onSuccess: () => setDraft(null) })
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter') save()
    else if (event.key === 'Escape') setDraft(null)
  }
  return (
    <span className="flex min-w-0 flex-1 flex-col gap-1">
      <input
        autoFocus
        aria-label="Title"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={onKeyDown}
        onBlur={save}
        className="h-8 w-full rounded-md border border-indigo-400 bg-transparent px-2 text-lg font-semibold outline-none"
      />
      {edit.isError && (
        <span role="alert" className="text-xs text-red-600 dark:text-red-400">
          {edit.error.message}
        </span>
      )}
    </span>
  )
}

/** "Elapsed 41 min · Cost $1.84" once a step has run (S3.5, TSK-FR-05). */
function StepTotals({ task }: { task: Task }) {
  const first = task.steps
    .map((s) => s.started_at)
    .filter((at): at is string => !!at)
    .sort()[0]
  if (!first) return null
  const running = task.steps.some((s) => s.status === 'running' || s.status === 'waiting')
  const last = task.steps
    .map((s) => s.finished_at)
    .filter((at): at is string => !!at)
    .sort()
    .at(-1)
  return (
    <>
      <span>Elapsed {duration(first, running ? null : (last ?? null))}</span>
      <span>Cost ${task.cost_usd.toFixed(2)}</span>
    </>
  )
}

/** "From investigation #N" for a fix task (S6.4). */
function OriginLink({ task }: { task: Task }) {
  const origin = useOriginLabel(task)
  if (!origin.data) return null
  return (
    <Link to={origin.data.to} className="text-indigo-600 hover:underline dark:text-indigo-400">
      {origin.data.label}
    </Link>
  )
}
