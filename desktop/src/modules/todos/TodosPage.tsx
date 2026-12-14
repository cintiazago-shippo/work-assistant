import { AlertTriangle, CalendarClock, CheckCheck, ListTodo, PartyPopper } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { isMac } from '@/shared/lib/platform'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { EmptyState } from '@/shared/ui/EmptyState'
import { Kbd } from '@/shared/ui/Kbd'

import { type TodoView, useMoveOverdueToToday, useTodoList, useTodoSummary } from './api'
import { QuickAdd } from './QuickAdd'
import { TodoItems } from './TodoItems'
import { UndoToast } from '@/shared/ui/UndoToast'

const VIEWS: { id: TodoView; label: string }[] = [
  { id: 'today', label: 'Today' },
  { id: 'upcoming', label: 'Upcoming' },
  { id: 'overdue', label: 'Overdue' },
  { id: 'done', label: 'Done' },
]

const EMPTY: Record<TodoView, { icon: typeof ListTodo; title: string; text: string }> = {
  today: {
    icon: ListTodo,
    title: 'Nothing to do today',
    text: 'Add what you want to get done: one line, e.g. “Review CET-88 !high @tomorrow”.',
  },
  upcoming: {
    icon: CalendarClock,
    title: 'Nothing planned yet',
    text: 'Add @tomorrow, @fri or @2026-12-24 to a todo to plan it ahead.',
  },
  overdue: { icon: PartyPopper, title: 'No overdue todos', text: 'You are all caught up.' },
  done: { icon: CheckCheck, title: 'Nothing done yet today', text: 'Checked todos show up here.' },
}

function OverdueBanner({ count, onShow }: { count: number; onShow: () => void }) {
  const moveAll = useMoveOverdueToToday()
  return (
    <div className="flex items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[13px] dark:border-amber-900/60 dark:bg-amber-950/30">
      <AlertTriangle className="size-4 shrink-0 text-amber-600" aria-hidden />
      <span className="flex-1">
        {count === 1 ? '1 todo is overdue.' : `${count} todos are overdue.`} Move them to today,
        reschedule or drop them.
      </span>
      <Button className="h-7" onClick={onShow}>
        Review
      </Button>
      <Button
        variant="primary"
        className="h-7"
        disabled={moveAll.isPending}
        onClick={() => moveAll.mutate()}
      >
        Move all to today
      </Button>
    </div>
  )
}

/** Todos (F7): quick add, Today / Upcoming / Overdue / Done, reorder, undo. */
export function TodosPage() {
  const [view, setView] = useState<TodoView>('today')
  const list = useTodoList(view)
  const summary = useTodoSummary()
  const quickAdd = useRef<HTMLInputElement>(null)

  // ⌘N / Ctrl+N: new todo (specs/08).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const mod = isMac() ? event.metaKey : event.ctrlKey
      if (mod && !event.shiftKey && event.key.toLowerCase() === 'n') {
        event.preventDefault()
        quickAdd.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const counts: Partial<Record<TodoView, number>> = summary.data
    ? {
        today: summary.data.open_today + summary.data.overdue,
        overdue: summary.data.overdue,
        done: summary.data.done_today,
      }
    : {}
  const overdue = summary.data?.overdue ?? 0
  const empty = EMPTY[view]

  return (
    <div className="mx-auto max-w-3xl space-y-4 py-6">
      <QuickAdd ref={quickAdd} autoFocus />

      <div role="tablist" aria-label="Views" className="flex items-center gap-1">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            type="button"
            role="tab"
            aria-selected={view === v.id}
            onClick={() => setView(v.id)}
            className={cn(
              'flex h-7 items-center gap-1.5 rounded-md px-2.5 text-[13px]',
              view === v.id
                ? 'bg-zinc-200/70 font-medium dark:bg-zinc-800'
                : 'text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-900',
            )}
          >
            {v.label}
            {counts[v.id] ? (
              <span
                className={cn(
                  'text-xs',
                  v.id === 'overdue' ? 'text-red-600 dark:text-red-400' : 'text-zinc-500',
                )}
              >
                {counts[v.id]}
              </span>
            ) : null}
          </button>
        ))}
        <span className="ml-auto text-xs text-zinc-400">
          <Kbd keys="N" /> new · {isMac() ? '⌥↑↓' : 'Alt+↑↓'} reorder · Space check
        </span>
      </div>

      {view === 'today' && overdue > 0 && (
        <OverdueBanner count={overdue} onShow={() => setView('overdue')} />
      )}

      <div role="tabpanel" aria-label={VIEWS.find((v) => v.id === view)?.label}>
        {list.isPending && <p className="px-2 text-zinc-500">Loading…</p>}
        {list.isError && (
          <p role="alert" className="px-2 text-red-600 dark:text-red-400">
            Could not load todos: {list.error.message}
          </p>
        )}
        {list.isSuccess && list.data.items.length === 0 && (
          <EmptyState icon={empty.icon} title={empty.title}>
            {empty.text}
          </EmptyState>
        )}
        {list.isSuccess && list.data.items.length > 0 && (
          <TodoItems view={view} items={list.data.items} />
        )}
      </div>

      <UndoToast />
    </div>
  )
}
