import { type FormEvent, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { ApiError } from '@/shared/api/client'
import { isMac } from '@/shared/lib/platform'
import { Button } from '@/shared/ui/Button'
import { Dialog } from '@/shared/ui/Dialog'

import { type NewTask, type Task, useCreateTask, useTasks } from './api'
import { isJiraKey } from './format'
import { useNewTask } from './newTask'
import { RepoPicker } from './RepoPicker'

/** Where ⌘N means "New task" (M3-D13): the Tasks section and the dashboard. */
const SHORTCUT_PAGES = ['/tasks', '/dashboard']

/**
 * New task (TSK-FR-01, DSH-FR-03): a Jira key or a title, then the repos (M3-D15).
 * Mounted by the shell on every page so the dashboard's quick action can open it.
 */
export function NewTaskDialog() {
  const open = useNewTask((s) => s.open)
  const show = useNewTask((s) => s.show)
  const location = useLocation()

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const modifier = isMac() ? event.metaKey : event.ctrlKey
      if (!modifier || event.shiftKey || event.altKey || event.key.toLowerCase() !== 'n') return
      if (!SHORTCUT_PAGES.some((p) => location.pathname.startsWith(p))) return
      event.preventDefault()
      show()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [location.pathname, show])

  return open ? <NewTaskSteps /> : null
}

function NewTaskSteps() {
  const hide = useNewTask((s) => s.hide)
  const navigate = useNavigate()
  const [created, setCreated] = useState<Task | null>(null)

  if (!created) {
    return (
      <Dialog title="New task" onClose={hide}>
        <CreateForm onCreated={setCreated} onClose={hide} />
      </Dialog>
    )
  }
  const label = created.jira ? `${created.jira.key} · ${created.title}` : created.title
  return (
    <Dialog title="Pick the repos" onClose={hide} className="max-w-2xl">
      <p className="mb-3 text-zinc-500">
        Created <span className="font-medium text-zinc-800 dark:text-zinc-200">{label}</span>. Which
        repositories will it change?
      </p>
      <RepoPicker
        task={created}
        cancelLabel="Skip"
        onCancel={hide}
        onSaved={(task) => {
          hide()
          void navigate(`/tasks/${task.id}`)
        }}
      />
    </Dialog>
  )
}

function CreateForm({ onCreated, onClose }: { onCreated: (t: Task) => void; onClose: () => void }) {
  const create = useCreateTask()
  const tasks = useTasks()
  const [text, setText] = useState('')
  const [description, setDescription] = useState('')
  const fromJira = isJiraKey(text)

  const submit = (body: NewTask) => create.mutate(body, { onSuccess: onCreated })
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    const value = text.trim()
    if (!value) return
    submit(
      fromJira
        ? { jira_key: value.toUpperCase() }
        : { title: value, ...(description.trim() ? { description_md: description } : {}) },
    )
  }

  const problem = create.error instanceof ApiError ? create.error.problem : null
  const key = text.trim().toUpperCase()
  const existing =
    problem?.code === 'TASK_EXISTS'
      ? tasks.data?.find(
          (t) => t.jira?.key === key && t.status !== 'done' && t.status !== 'cancelled',
        )
      : undefined

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <label className="block space-y-1">
        <span className="text-xs font-medium text-zinc-600 dark:text-zinc-400">
          Jira key or title
        </span>
        <input
          autoFocus
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            create.reset()
          }}
          placeholder="CET-88, or what to do"
          className="h-9 w-full rounded-md border border-zinc-300 bg-transparent px-2.5 outline-none focus:border-indigo-500 dark:border-zinc-700"
        />
      </label>
      <p className="text-xs text-zinc-500">
        {fromJira
          ? `Title, description, labels and components come from ${key} (read only).`
          : 'Not a Jira key: the task is created by hand with this title.'}
      </p>
      {!fromJira && (
        <label className="block space-y-1">
          <span className="text-xs font-medium text-zinc-600 dark:text-zinc-400">
            Description (optional, markdown)
          </span>
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={3}
            className="w-full rounded-md border border-zinc-300 bg-transparent px-2.5 py-1.5 outline-none focus:border-indigo-500 dark:border-zinc-700"
          />
        </label>
      )}

      {problem && (
        <div role="alert" className="space-y-2 text-red-600 dark:text-red-400">
          {problem.code === 'JIRA_NOT_CONNECTED' ? (
            <>
              <p>
                Atlassian isn't connected.{' '}
                <Link to="/settings" onClick={onClose} className="underline">
                  Connect it in Settings
                </Link>
                , or create the task without Jira.
              </p>
              <Button onClick={() => submit({ title: key })}>Create without Jira</Button>
            </>
          ) : problem.code === 'TASK_EXISTS' ? (
            <p>
              {key} already has a task.{' '}
              {existing && (
                <Link to={`/tasks/${existing.id}`} onClick={onClose} className="underline">
                  Open it
                </Link>
              )}
            </p>
          ) : problem.status === 404 ? (
            <p>Jira has no {key}.</p>
          ) : (
            <p>{create.error?.message}</p>
          )}
        </div>
      )}

      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" disabled={!text.trim() || create.isPending}>
          {create.isPending ? (fromJira ? 'Reading Jira…' : 'Creating…') : 'Create task'}
        </Button>
      </div>
    </form>
  )
}
