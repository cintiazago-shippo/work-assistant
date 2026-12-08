import { Check } from 'lucide-react'
import { Link } from 'react-router'

import { cn } from '@/shared/ui/cn'

import { useTodoAction, useTodoList } from './api'
import { PriorityBadge } from './PriorityBadge'
import { QuickAdd } from './QuickAdd'
import { TodoTitle } from './TodoTitle'

const SHOWN = 7

/** Dashboard: quick add and the top of today's list, checkable in place (F1, F7). */
export function TodayWidget() {
  const list = useTodoList('today')
  const action = useTodoAction()

  if (list.isPending) return <p className="text-zinc-500">Loading…</p>
  if (list.isError) throw list.error // the widget frame shows an error tile

  const items = list.data.items
  const hidden = items.length - SHOWN

  return (
    <div className="space-y-3">
      <QuickAdd placeholder="Add a todo…  !high #tag @fri" />
      {items.length === 0 ? (
        <p className="py-2 text-center text-zinc-500">Nothing left for today.</p>
      ) : (
        <ul aria-label="Today's todos" className="space-y-0.5">
          {items.slice(0, SHOWN).map((todo) => (
            <li key={todo.id} aria-label={todo.title} className="flex items-center gap-2 py-1">
              <button
                type="button"
                role="checkbox"
                aria-checked={false}
                aria-label={`Check ${todo.title}`}
                onClick={() => action.mutate({ todo, action: 'complete' })}
                className="flex size-4 shrink-0 items-center justify-center rounded-full border border-zinc-400 text-transparent hover:border-indigo-500 hover:text-indigo-500 dark:border-zinc-600"
              >
                <Check className="size-3" aria-hidden />
              </button>
              <span className="min-w-0 flex-1 truncate">
                <TodoTitle todo={todo} />
              </span>
              {todo.overdue && (
                <span className="shrink-0 text-xs text-red-600 dark:text-red-400">overdue</span>
              )}
              <PriorityBadge priority={todo.priority} />
            </li>
          ))}
        </ul>
      )}
      {hidden > 0 && (
        <Link
          to="/todos"
          className={cn('block text-xs text-indigo-600 hover:underline dark:text-indigo-400')}
        >
          +{hidden} more
        </Link>
      )}
    </div>
  )
}
