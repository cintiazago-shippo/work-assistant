import { Hammer, Plus, Search } from 'lucide-react'
import { Route, Routes, useSearchParams } from 'react-router'

import { isMac } from '@/shared/lib/platform'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { EmptyState } from '@/shared/ui/EmptyState'

import { type TaskStatus, useTasks } from './api'
import { ALL_STATUSES, matches, reposOf, STATUS } from './format'
import { useNewTask } from './newTask'
import { TaskBoard } from './TaskBoard'
import { TaskDetail } from './TaskDetail'
import { TaskList } from './TaskList'

/** Tasks (F3): the board or list at `/tasks`, a task at `/tasks/<id>`. */
export function TasksPage() {
  return (
    <Routes>
      <Route index element={<TasksOverview />} />
      <Route path=":taskId" element={<TaskDetail />} />
    </Routes>
  )
}

const FIELD =
  'h-8 rounded-md border border-zinc-300 bg-transparent px-2.5 outline-none focus:border-indigo-500 dark:border-zinc-700'

function TasksOverview() {
  const tasks = useTasks()
  const show = useNewTask((s) => s.show)
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'list' ? 'list' : 'board'
  const search = params.get('q') ?? ''
  const repo = params.get('repo')
  const status = params.get('status') as TaskStatus | 'open' | 'all' | null

  const set = (key: string, value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(key, value)
        else next.delete(key)
        return next
      },
      { replace: true },
    )

  const all = tasks.data ?? []
  const shown = all.filter((t) => matches(t, search, repo))
  const listed = shown.filter((t) =>
    !status || status === 'open'
      ? t.status !== 'cancelled'
      : status === 'all'
        ? true
        : t.status === status,
  )

  return (
    <div className="space-y-4 py-5">
      <div className="flex flex-wrap items-center gap-2">
        <div
          role="group"
          aria-label="View"
          className="flex rounded-lg bg-zinc-100 p-0.5 dark:bg-zinc-900"
        >
          {(['board', 'list'] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => set('view', v === 'list' ? 'list' : null)}
              className={cn(
                'h-7 rounded-md px-3 text-[13px] capitalize',
                view === v
                  ? 'bg-white font-medium shadow-xs dark:bg-zinc-800'
                  : 'text-zinc-500 hover:text-zinc-800',
              )}
            >
              {v}
            </button>
          ))}
        </div>
        <label className="relative">
          <Search
            className="pointer-events-none absolute top-2 left-2.5 size-4 text-zinc-400"
            aria-hidden
          />
          <input
            aria-label="Search tasks"
            placeholder="Search or CET-…"
            value={search}
            onChange={(e) => set('q', e.target.value)}
            className={cn(FIELD, 'w-64 pl-8')}
          />
        </label>
        <select
          aria-label="Repo"
          value={repo ?? ''}
          onChange={(e) => set('repo', e.target.value)}
          className={FIELD}
        >
          <option value="">All repos</option>
          {reposOf(all).map((r) => (
            <option key={r.path} value={r.path}>
              {r.name}
            </option>
          ))}
        </select>
        {view === 'list' && (
          <select
            aria-label="Status"
            value={status ?? 'open'}
            onChange={(e) => set('status', e.target.value === 'open' ? null : e.target.value)}
            className={FIELD}
          >
            <option value="open">All but cancelled</option>
            <option value="all">Everything</option>
            {ALL_STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS[s].label}
              </option>
            ))}
          </select>
        )}
        <div className="flex-1" />
        <Button variant="primary" onClick={show}>
          <Plus className="size-3.5" aria-hidden />
          New task
          <span className="text-xs text-indigo-200">{isMac() ? '⌘N' : 'Ctrl+N'}</span>
        </Button>
      </div>

      {tasks.isPending && <p className="text-zinc-500">Loading…</p>}
      {tasks.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Could not load tasks: {tasks.error.message}
        </p>
      )}
      {tasks.isSuccess && all.length === 0 && (
        <EmptyState
          icon={Hammer}
          title="No tasks yet"
          action={
            <Button variant="primary" onClick={show}>
              New task
            </Button>
          }
        >
          Create one from a Jira key: the ticket is imported, then pick the repos it changes.
        </EmptyState>
      )}
      {tasks.isSuccess && all.length > 0 && view === 'board' && <TaskBoard tasks={shown} />}
      {tasks.isSuccess &&
        all.length > 0 &&
        view === 'list' &&
        (listed.length > 0 ? (
          <TaskList tasks={listed} />
        ) : (
          <p className="py-8 text-center text-zinc-500">No task matches these filters.</p>
        ))}
    </div>
  )
}
