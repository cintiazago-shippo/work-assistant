import { CalendarDays, Hash, Link2, Plus } from 'lucide-react'
import { type FormEvent, type Ref, useState } from 'react'

import { ApiError } from '@/shared/api/client'
import { useDebounced } from '@/shared/lib/useDebounced'
import { cn } from '@/shared/ui/cn'

import { type ParsedTodo, type Todo, useAddTodo, useParsedTodo } from './api'
import { formatDue } from './format'
import { PriorityBadge } from './PriorityBadge'

function Preview({ parsed }: { parsed: ParsedTodo }) {
  return (
    <div
      aria-label="Preview"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1 text-xs text-zinc-500 dark:text-zinc-400"
    >
      <span className="flex items-center gap-1">
        <CalendarDays className="size-3.5" aria-hidden />
        {formatDue(parsed.due_date)}
      </span>
      {parsed.priority !== 'medium' && <PriorityBadge priority={parsed.priority} />}
      {parsed.tags.map((tag) => (
        <span key={tag} className="flex items-center">
          <Hash className="size-3" aria-hidden />
          {tag}
        </span>
      ))}
      {parsed.links.map((link) => (
        <span key={link.key} className="flex items-center gap-1">
          <Link2 className="size-3.5" aria-hidden />
          {link.key}
        </span>
      ))}
    </div>
  )
}

/**
 * One line, inline syntax (TOD-FR-01): `Review CET-88 !high #reviews @tomorrow`.
 * Enter adds and keeps the focus for the next one; Esc clears.
 */
export function QuickAdd({
  autoFocus,
  className,
  ref,
  onAdded,
  onEscape,
  resetKey,
  placeholder = 'Add a todo…  e.g. Review CET-88 !high #reviews @tomorrow',
}: {
  autoFocus?: boolean
  className?: string
  ref?: Ref<HTMLInputElement>
  /** After a todo was added (the quick-add window closes itself). */
  onAdded?: (todo: Todo) => void
  /** Esc on an empty field. */
  onEscape?: () => void
  /** Changing it clears the field (window shown again). */
  resetKey?: number
  placeholder?: string
}) {
  const [text, setText] = useState('')
  const [lastReset, setLastReset] = useState(resetKey)
  if (resetKey !== lastReset) {
    // Reset during render (not in an effect) so the old text never flashes.
    setLastReset(resetKey)
    setText('')
  }
  const debounced = useDebounced(text.trim())
  const preview = useParsedTodo(debounced)
  const add = useAddTodo()

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!text.trim() || add.isPending) return
    add.mutate(text, {
      onSuccess: (todo) => {
        setText('')
        onAdded?.(todo)
      },
    })
  }

  const error = add.error ?? (debounced && preview.error instanceof ApiError ? preview.error : null)

  return (
    <form onSubmit={submit} className={cn('space-y-1.5', className)}>
      <div className="flex h-9 items-center gap-2 rounded-md border border-zinc-300 px-2.5 focus-within:border-indigo-500 dark:border-zinc-700">
        <Plus className="size-4 shrink-0 text-zinc-400" aria-hidden />
        <input
          ref={ref}
          aria-label="New todo"
          placeholder={placeholder}
          autoFocus={autoFocus}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            add.reset()
          }}
          onKeyDown={(e) => {
            if (e.key !== 'Escape') return
            if (text) setText('')
            else onEscape?.()
          }}
          className="h-full flex-1 bg-transparent outline-none placeholder:text-zinc-400"
        />
      </div>
      {error ? (
        <p role="alert" className="px-1 text-xs text-red-600 dark:text-red-400">
          {error.message}
        </p>
      ) : (
        text.trim() &&
        preview.data &&
        debounced === text.trim() && <Preview parsed={preview.data} />
      )}
    </form>
  )
}
