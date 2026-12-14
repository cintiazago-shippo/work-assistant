import { type DragEvent, type KeyboardEvent, useLayoutEffect, useRef, useState } from 'react'

import { cn } from '@/shared/ui/cn'

import {
  type Todo,
  type TodoView,
  useDeleteTodo,
  useEditTodo,
  useMoveTodo,
  useTodoAction,
} from './api'
import { type RowActions, TodoRow } from './TodoRow'
import { useUndo } from '@/shared/lib/undo'

interface Drop {
  targetId: string
  above: boolean
}

/**
 * The list of one view. Keyboard (specs/08): ↑/↓ or j/k move the focus, Space or x
 * checks, Enter or e edits, Delete removes (Undo 5 s), ⌥↑/⌥↓ reorders (TOD-FR-03).
 * Rows can also be dragged. Reordering stays within the same due date, because the
 * list is sorted by due date first.
 */
export function TodoItems({ view, items }: { view: TodoView; items: Todo[] }) {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [dragId, setDragId] = useState<string | null>(null)
  const [drop, setDrop] = useState<Drop | null>(null)
  const listRef = useRef<HTMLUListElement>(null)

  const action = useTodoAction()
  const edit = useEditTodo()
  const remove = useDeleteTodo()
  const move = useMoveTodo()
  const offerUndo = useUndo((s) => s.offer)
  const error = action.error ?? edit.error ?? remove.error ?? move.error

  const canReorder = view !== 'done'

  const actions: RowActions = {
    toggle: (todo) =>
      action.mutate({ todo, action: todo.status === 'done' ? 'reopen' : 'complete' }),
    edit: (todo, changes) => edit.mutate({ todo, changes }),
    drop: (todo) => action.mutate({ todo, action: 'drop' }),
    remove: (todo) => {
      const deleted = remove.mutateAsync(todo)
      offerUndo(`Deleted “${truncate(todo.title)}”`, () => {
        // Restore only once the delete has landed, or it would win the race.
        void deleted.then(() => action.mutate({ todo, action: 'restore' })).catch(() => {})
      })
    },
  }

  const focusRow = (index: number) => {
    const rows = listRef.current?.querySelectorAll<HTMLElement>('[data-todo-row]')
    rows?.[Math.max(0, Math.min(index, rows.length - 1))]?.focus()
  }

  // A reordered row is focused by id once the list has re-rendered: moving a DOM node
  // drops its focus, and focusing "the row at index n" raced the optimistic update.
  const refocusId = useRef<string | null>(null)
  const focusTodo = (id: string) =>
    listRef.current?.querySelector<HTMLElement>(`[data-todo-id="${CSS.escape(id)}"]`)?.focus()
  useLayoutEffect(() => {
    if (!refocusId.current) return
    focusTodo(refocusId.current)
    refocusId.current = null // once: a later live refresh must not steal the focus
  }, [items])

  /** Move `todo` to `index` in `items` (its position after the move). */
  const moveTo = (todo: Todo, index: number) => {
    const rest = items.filter((t) => t.id !== todo.id)
    const after = rest[index - 1] ?? null
    const before = rest[index] ?? null
    const sameDay = (t: Todo | null) => t === null || t.due_date === todo.due_date
    if (!sameDay(after) && !sameDay(before)) return
    move.mutate({ todo, afterId: after?.id ?? null, beforeId: before?.id ?? null })
  }

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const row = (event.target as HTMLElement).closest<HTMLElement>('[data-todo-row]')
    if (!row || editingId) return
    const index = Number(row.dataset.index)
    const todo = items[index]
    if (!todo) return
    const key = event.key
    refocusId.current = null // only the latest reorder keeps the focus
    let handled = true
    if (event.altKey && (key === 'ArrowUp' || key === 'ArrowDown')) {
      const target = key === 'ArrowUp' ? index - 1 : index + 1
      const neighbour = items[target]
      if (canReorder && neighbour && neighbour.due_date === todo.due_date) {
        refocusId.current = todo.id
        moveTo(todo, target)
      }
    } else if (key === 'ArrowDown' || key === 'j') focusRow(index + 1)
    else if (key === 'ArrowUp' || key === 'k') focusRow(index - 1)
    else if (key === ' ' || key === 'x') actions.toggle(todo)
    else if ((key === 'Enter' || key === 'e') && todo.status !== 'done') setEditingId(todo.id)
    else if (key === 'Delete' || key === 'Backspace') {
      actions.remove(todo)
      requestAnimationFrame(() => focusRow(index))
    } else handled = false
    if (handled) event.preventDefault()
  }

  // ------------------------------------------------------------------ drag and drop

  const dragged = items.find((t) => t.id === dragId)

  const onDragOver = (event: DragEvent<HTMLLIElement>, target: Todo) => {
    if (!dragged || target.id === dragged.id || target.due_date !== dragged.due_date) return
    event.preventDefault()
    const box = event.currentTarget.getBoundingClientRect()
    setDrop({ targetId: target.id, above: event.clientY < box.top + box.height / 2 })
  }

  const onDrop = (event: DragEvent<HTMLLIElement>) => {
    event.preventDefault()
    if (dragged && drop) {
      const rest = items.filter((t) => t.id !== dragged.id)
      const targetIndex = rest.findIndex((t) => t.id === drop.targetId)
      moveTo(dragged, drop.above ? targetIndex : targetIndex + 1)
    }
    setDragId(null)
    setDrop(null)
  }

  return (
    <>
      {error && (
        <p role="alert" className="px-2 pb-2 text-xs text-red-600 dark:text-red-400">
          {error.message}
        </p>
      )}
      <ul
        ref={listRef}
        aria-label="Todos"
        onKeyDown={onKeyDown}
        className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800"
      >
        {items.map((todo, index) => (
          <li
            key={todo.id}
            data-todo-row
            data-todo-id={todo.id}
            data-index={index}
            tabIndex={0}
            aria-label={todo.title}
            draggable={canReorder && editingId !== todo.id}
            onDragStart={(e) => {
              e.dataTransfer.effectAllowed = 'move'
              setDragId(todo.id)
            }}
            onDragEnd={() => {
              setDragId(null)
              setDrop(null)
            }}
            onDragOver={(e) => onDragOver(e, todo)}
            onDrop={onDrop}
            className={cn(
              'relative outline-none focus-visible:bg-indigo-50 dark:focus-visible:bg-indigo-950/40',
              dragId === todo.id && 'opacity-40',
            )}
          >
            {drop?.targetId === todo.id && (
              <span
                aria-hidden
                className={cn(
                  'absolute inset-x-2 h-0.5 rounded bg-indigo-500',
                  drop.above ? '-top-px' : '-bottom-px',
                )}
              />
            )}
            <TodoRow
              todo={todo}
              view={view}
              editing={editingId === todo.id}
              onEditingChange={(editing) => {
                setEditingId(editing ? todo.id : null)
                if (!editing) requestAnimationFrame(() => focusRow(index))
              }}
              actions={actions}
              draggable={canReorder}
            />
          </li>
        ))}
      </ul>
    </>
  )
}

function truncate(text: string, max = 40): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}
