import { ListTodo } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { EmptyState } from '@/shared/ui/EmptyState'

import { useCreateTodo, useTodos } from './api'

/** Minimal list until the Todos UI slice (S1.3, docs/plans/M1-daily-core.md). */
export function TodosPage() {
  const items = useTodos()
  const create = useCreateTodo()
  const [title, setTitle] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    create.mutate(title, { onSuccess: () => setTitle('') })
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4 py-6">
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="New todo"
          placeholder="Add todo… e.g. Review CET-88 !high @tomorrow"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className="h-8 flex-1 rounded-md border border-zinc-300 bg-transparent px-2.5 outline-none focus:border-indigo-500 dark:border-zinc-700"
        />
        <Button type="submit" variant="primary" disabled={create.isPending}>
          Add
        </Button>
      </form>
      {create.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          {create.error.message}
        </p>
      )}

      {items.isPending && <p className="text-zinc-500">Loading…</p>}
      {items.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Could not load todos: {items.error.message}
        </p>
      )}
      {items.isSuccess && items.data.items.length === 0 && (
        <EmptyState icon={ListTodo} title="No todos yet">
          Add the first one above.
        </EmptyState>
      )}
      {items.isSuccess && items.data.items.length > 0 && (
        <ul className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800">
          {items.data.items.map((item) => (
            <li key={item.id} className="px-3 py-2">
              {item.title}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
