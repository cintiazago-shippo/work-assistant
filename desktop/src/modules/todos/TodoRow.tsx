import { Check, GripVertical, NotebookText, Pencil, Trash2 } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import type { Priority, Todo, TodoChanges, TodoView } from './api'
import { formatDue, localToday, MAX_NOTES, MAX_TAGS, parseTags, sameTags } from './format'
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
  const [tags, setTags] = useState(todo.tags.join(' '))
  const [notes, setNotes] = useState(todo.notes ?? '')
  const parsedTags = parseTags(tags)
  const tooManyTags = parsedTags.length > MAX_TAGS

  const save = () => {
    if (!title.trim() || tooManyTags) return
    const changes: TodoChanges = {}
    if (title.trim() !== todo.title) changes.title = title.trim()
    if (priority !== todo.priority) changes.priority = priority
    if (due !== todo.due_date) changes.due_date = due
    if (!sameTags(parsedTags, todo.tags)) changes.tags = parsedTags
    const newNotes = notes.trim() ? notes : null
    if (newNotes !== (todo.notes ?? null)) changes.notes = newNotes // null clears them
    onSave(changes)
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    save()
  }
  // In Notes, Enter adds a line; ⌘Enter / Ctrl+Enter saves.
  const notesKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault()
      save()
    }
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
      <input
        aria-label="Tags"
        placeholder="tags"
        value={tags}
        onChange={(e) => setTags(e.target.value)}
        aria-invalid={tooManyTags}
        className={cn(
          'h-7 w-40 rounded border bg-transparent px-2 text-xs dark:border-zinc-700',
          tooManyTags ? 'border-red-500' : 'border-zinc-300',
        )}
      />
      <textarea
        aria-label="Notes"
        placeholder="Notes (⌘Enter saves)"
        rows={Math.min(6, Math.max(2, notes.split('\n').length))}
        maxLength={MAX_NOTES}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        onKeyDown={notesKey}
        className="w-full basis-full rounded border border-zinc-300 bg-transparent px-2 py-1 text-xs outline-none focus:border-indigo-500 dark:border-zinc-700"
      />
      <div className="flex basis-full items-center gap-2">
        {tooManyTags && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400">
            At most {MAX_TAGS} tags.
          </p>
        )}
        <span className="ml-auto" />
        <Button type="submit" variant="primary" className="h-7" disabled={tooManyTags}>
          Save
        </Button>
        <Button className="h-7" onClick={onCancel}>
          Cancel
        </Button>
      </div>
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
          {todo.top3_rank != null && view === 'today' && (
            <span
              className="shrink-0 rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] font-medium text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
              title={`Number ${todo.top3_rank} of the top 3 you chose when you closed yesterday`}
            >
              Top 3
            </span>
          )}
          <span
            className={cn('min-w-0 flex-1 truncate', done && 'text-zinc-400 line-through')}
            onDoubleClick={() => onEditingChange(true)}
          >
            <TodoTitle todo={todo} />
          </span>
          {todo.notes && (
            <button
              type="button"
              aria-label={`Notes: ${todo.notes}`}
              title={todo.notes}
              onClick={() => onEditingChange(true)}
              className="shrink-0 text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-300"
            >
              <NotebookText className="size-3.5" aria-hidden />
            </button>
          )}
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
