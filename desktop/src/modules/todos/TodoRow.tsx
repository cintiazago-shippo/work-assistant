import { Check, GripVertical, Pencil, Trash2 } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import type { Priority, Todo, TodoChanges, TodoView } from './api'
import { formatDue, localToday } from './format'
import { PriorityBadge } from './PriorityBadge'
import { TodoTitle } from './TodoTitle'

const PRIORITIES: Priority[] = ['low', 'medium', 'high', 'urgent']

export interface RowActions {
  toggle: (todo: Todo) => void
  edit: (todo: Todo, changes: TodoChanges) => void
  remove: (todo: Todo) => void
  drop: (todo: Todo) => void
}

function EditForm({
  todo,
  onSave,
  onCancel,
}: {
  todo: Todo
  onSave: (changes: TodoChanges) => void
  onCancel: () => void
}) {
  const [title, setTitle] = useState(todo.title)
  const [priority, setPriority] = useState(todo.priority)
  const [due, setDue] = useState(todo.due_date)

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    const changes: TodoChanges = {}
    if (title.trim() !== todo.title) changes.title = title.trim()
    if (priority !== todo.priority) changes.priority = priority
    if (due !== todo.due_date) changes.due_date = due
    onSave(changes)
  }

  return (
    <form
      onSubmit={submit}
      onKeyDown={(e) => {
        e.stopPropagation() // list shortcuts are off while editing
        if (e.key === 'Escape') onCancel()
      }}
      className="flex flex-1 flex-wrap items-center gap-2"
    >
      <input
        aria-label="Title"
        autoFocus
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        className="h-7 min-w-48 flex-1 rounded border border-indigo-500 bg-transparent px-2 outline-none"
      />
      <select
        aria-label="Priority"
        value={priority}
        onChange={(e) => setPriority(e.target.value as Priority)}
        className="h-7 rounded border border-zinc-300 bg-transparent px-1 text-xs dark:border-zinc-700"
      >
        {PRIORITIES.map((p) => (
          <option key={p} value={p}>
            {p}
          </option>
        ))}
      </select>
      <input
        aria-label="Due date"
        type="date"
        min={localToday()}
        value={due}
        onChange={(e) => setDue(e.target.value)}
        className="h-7 rounded border border-zinc-300 bg-transparent px-1 text-xs dark:border-zinc-700"
      />
      <Button type="submit" variant="primary" className="h-7">
        Save
      </Button>
      <Button className="h-7" onClick={onCancel}>
        Cancel
      </Button>
    </form>
  )
}

/** One todo: check, title with links, priority, tags, due date and its actions. */
export function TodoRow({
  todo,
  view,
  editing,
  onEditingChange,
  actions,
  draggable,
}: {
  todo: Todo
  view: TodoView
  editing: boolean
  onEditingChange: (editing: boolean) => void
  actions: RowActions
  draggable: boolean
}) {
  const done = todo.status === 'done'
  const showDue = view !== 'done' && (view !== 'today' || todo.overdue)

  return (
    <div className="group flex min-h-10 items-center gap-2.5 px-2 py-1.5">
      {draggable && !editing ? (
        <GripVertical
          className="size-3.5 shrink-0 cursor-grab text-zinc-300 opacity-0 group-hover:opacity-100 dark:text-zinc-600"
          aria-hidden
        />
      ) : (
        <span className="w-3.5 shrink-0" />
      )}
      <button
        type="button"
        role="checkbox"
        aria-checked={done}
        aria-label={done ? `Uncheck ${todo.title}` : `Check ${todo.title}`}
        tabIndex={-1}
        onClick={() => actions.toggle(todo)}
        className={cn(
          'flex size-4 shrink-0 items-center justify-center rounded-full border',
          done
            ? 'border-indigo-600 bg-indigo-600 text-white'
            : 'border-zinc-400 hover:border-indigo-500 dark:border-zinc-600',
        )}
      >
        {done && <Check className="size-3" aria-hidden />}
      </button>

      {editing ? (
        <EditForm
          todo={todo}
          onCancel={() => onEditingChange(false)}
          onSave={(changes) => {
            if (Object.keys(changes).length > 0) actions.edit(todo, changes)
            onEditingChange(false)
          }}
        />
      ) : (
        <>
          <span
            className={cn('min-w-0 flex-1 truncate', done && 'text-zinc-400 line-through')}
            onDoubleClick={() => onEditingChange(true)}
          >
            <TodoTitle todo={todo} />
          </span>
          {todo.tags.map((tag) => (
            <span key={tag} className="shrink-0 text-xs text-zinc-400">
              #{tag}
            </span>
          ))}
          {todo.source === 'mcp' && (
            <span
              className="shrink-0 text-xs text-zinc-400"
              title="Added through the app's MCP server"
            >
              via Claude Code
            </span>
          )}
          <PriorityBadge priority={todo.priority} />
          {showDue && (
            <span
              className={cn(
                'shrink-0 text-xs',
                todo.overdue ? 'text-red-600 dark:text-red-400' : 'text-zinc-500',
              )}
            >
              {formatDue(todo.due_date)}
            </span>
          )}
          {todo.overdue && (
            <span className="flex shrink-0 gap-1">
              <Button
                className="h-6 px-2 text-xs"
                onClick={() => actions.edit(todo, { due_date: localToday() })}
              >
                Move to today
              </Button>
              <Button className="h-6 px-2 text-xs" onClick={() => onEditingChange(true)}>
                Reschedule
              </Button>
              <Button className="h-6 px-2 text-xs" onClick={() => actions.drop(todo)}>
                Drop
              </Button>
            </span>
          )}
          <span className="flex shrink-0 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100">
            {!done && (
              <Button
                variant="ghost"
                className="h-6 px-1.5"
                aria-label={`Edit ${todo.title}`}
                tabIndex={-1}
                onClick={() => onEditingChange(true)}
              >
                <Pencil className="size-3.5" aria-hidden />
              </Button>
            )}
            <Button
              variant="ghost"
              className="h-6 px-1.5"
              aria-label={`Delete ${todo.title}`}
              tabIndex={-1}
              onClick={() => actions.remove(todo)}
            >
              <Trash2 className="size-3.5" aria-hidden />
            </Button>
          </span>
        </>
      )}
    </div>
  )
}
