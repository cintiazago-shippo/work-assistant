import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Todo = components['schemas']['TodoResponse']
export type TodoList = components['schemas']['TodoList']
export type ParsedTodo = components['schemas']['ParsedTodoResponse']
export type TodoSummary = components['schemas']['TodoSummaryResponse']
export type TodoView = 'today' | 'upcoming' | 'overdue' | 'done'
export type TodoAction = 'complete' | 'reopen' | 'drop' | 'restore'
export type Priority = Todo['priority']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const todoKeys = {
  all: ['todos'] as const,
  lists: () => ['todos', 'list'] as const,
  list: (view: TodoView) => ['todos', 'list', view] as const,
  summary: () => ['todos', 'summary'] as const,
  parse: (text: string) => ['todos', 'parse', text] as const,
}

export function useTodoList(view: TodoView) {
  return useQuery({
    queryKey: todoKeys.list(view),
    queryFn: () => unwrap(api().GET('/api/v1/todos', { params: { query: { view } } })),
  })
}

export function useTodoSummary() {
  return useQuery({
    queryKey: todoKeys.summary(),
    queryFn: () => unwrap(api().GET('/api/v1/todos/summary')),
  })
}

/** Live preview of a quick-add line (TOD-FR-01). Pass the debounced text. */
export function useParsedTodo(text: string) {
  return useQuery({
    queryKey: todoKeys.parse(text),
    queryFn: () => unwrap(api().POST('/api/v1/todos:parse', { body: { text } })),
    enabled: text.trim().length > 0,
    staleTime: Infinity,
    retry: false,
  })
}

// ----------------------------------------------------------------------------- optimistic updates

type Snapshot = [readonly unknown[], TodoList | undefined][]

/**
 * Changes every cached list at once (TOD-NFR-01: feels instant) and returns what to restore
 * if the server says no. The server's answer and live events then refetch the real lists.
 */
async function updateLists(
  queryClient: QueryClient,
  change: (items: Todo[], view: TodoView) => Todo[],
): Promise<Snapshot> {
  await queryClient.cancelQueries({ queryKey: todoKeys.lists() })
  const snapshot = queryClient.getQueriesData<TodoList>({ queryKey: todoKeys.lists() })
  for (const [key, data] of snapshot) {
    if (!data) continue
    const view = key[2] as TodoView
    queryClient.setQueryData<TodoList>(key, { items: change(data.items, view) })
  }
  return snapshot
}

function restore(queryClient: QueryClient, snapshot: Snapshot | undefined) {
  for (const [key, data] of snapshot ?? []) queryClient.setQueryData(key, data)
}

function useTodoMutation<V>(
  mutationFn: (variables: V) => Promise<unknown>,
  optimistic: (items: Todo[], view: TodoView, variables: V) => Todo[],
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onMutate: (variables: V) =>
      updateLists(queryClient, (items, view) => optimistic(items, view, variables)),
    onError: (_error, _variables, snapshot) => restore(queryClient, snapshot),
    onSettled: () => queryClient.invalidateQueries({ queryKey: todoKeys.all }),
  })
}

// ----------------------------------------------------------------------------- mutations

export function useAddTodo() {
  const queryClient = useQueryClient()
  return useMutation({
    /** Quick-add text: `Review CET-88 !high #reviews @tomorrow` (TOD-FR-01). */
    mutationFn: (text: string) => unwrap(api().POST('/api/v1/todos', { body: { text } })),
    onSuccess: (todo) => {
      // Show it at once in the list it belongs to, then let the refetch confirm.
      queryClient.setQueryData<TodoList>(todoKeys.list(viewOf(todo)), (data) =>
        data ? { items: [...data.items, todo] } : data,
      )
      return queryClient.invalidateQueries({ queryKey: todoKeys.all })
    },
  })
}

export function viewOf(todo: Todo): TodoView {
  if (todo.status === 'done') return 'done'
  const today = new Date().toLocaleDateString('sv') // YYYY-MM-DD in local time
  return todo.due_date > today ? 'upcoming' : 'today'
}

function runAction(todo: Todo, action: TodoAction) {
  const params = { params: { path: { todo_id: todo.id } } }
  switch (action) {
    case 'complete':
      return unwrap(api().POST('/api/v1/todos/{todo_id}:complete', params))
    case 'reopen':
      return unwrap(api().POST('/api/v1/todos/{todo_id}:reopen', params))
    case 'drop':
      return unwrap(api().POST('/api/v1/todos/{todo_id}:drop', params))
    case 'restore':
      return unwrap(api().POST('/api/v1/todos/{todo_id}:restore', params))
  }
}

export function useTodoAction() {
  return useTodoMutation(
    ({ todo, action }: { todo: Todo; action: TodoAction }) => runAction(todo, action),
    (items, view, { todo, action }) => {
      if (action === 'complete') {
        const done = { ...todo, status: 'done' as const, overdue: false }
        if (view === 'done') return [done, ...items.filter((t) => t.id !== todo.id)]
        return items.filter((t) => t.id !== todo.id)
      }
      if (action === 'drop') return items.filter((t) => t.id !== todo.id)
      if (action === 'reopen' && view === 'done') return items.filter((t) => t.id !== todo.id)
      return items
    },
  )
}

export function useDeleteTodo() {
  return useTodoMutation(
    (todo: Todo) =>
      unwrap(api().DELETE('/api/v1/todos/{todo_id}', { params: { path: { todo_id: todo.id } } })),
    (items, _view, todo) => items.filter((t) => t.id !== todo.id),
  )
}

export type TodoChanges = components['schemas']['EditTodoRequest']

export function useEditTodo() {
  return useTodoMutation(
    ({ todo, changes }: { todo: Todo; changes: TodoChanges }) =>
      unwrap(
        api().PATCH('/api/v1/todos/{todo_id}', {
          params: { path: { todo_id: todo.id }, header: { 'if-match': todo.version } },
          body: changes,
        }),
      ),
    (items, view, { todo, changes }) =>
      items.flatMap((t) => {
        if (t.id !== todo.id) return [t]
        const changed: Todo = {
          ...t,
          title: changes.title ?? t.title,
          priority: changes.priority ?? t.priority,
          due_date: changes.due_date ?? t.due_date,
          overdue: changes.due_date ? false : t.overdue,
        }
        // Rescheduled out of this view: it leaves the list.
        if (changes.due_date && view !== 'done' && viewOf(changed) !== view) return []
        return [changed]
      }),
  )
}

/** Place `todo` between two neighbours of the list as shown (TOD-FR-03). */
export function useMoveTodo() {
  return useTodoMutation(
    ({
      todo,
      afterId,
      beforeId,
    }: {
      todo: Todo
      afterId: string | null
      beforeId: string | null
    }) =>
      unwrap(
        api().POST('/api/v1/todos/{todo_id}:move', {
          params: { path: { todo_id: todo.id } },
          body: { after_id: afterId, before_id: beforeId },
        }),
      ),
    (items, _view, { todo, afterId, beforeId }) => {
      if (!items.some((t) => t.id === todo.id)) return items
      const rest = items.filter((t) => t.id !== todo.id)
      const index =
        beforeId !== null
          ? rest.findIndex((t) => t.id === beforeId)
          : afterId !== null
            ? rest.findIndex((t) => t.id === afterId) + 1
            : rest.length
      rest.splice(index < 0 ? rest.length : index, 0, todo)
      return rest
    },
  )
}

export function useMoveOverdueToToday() {
  return useTodoMutation(
    () => unwrap(api().POST('/api/v1/todos:move-overdue-to-today')),
    (items, view) =>
      view === 'overdue' ? [] : items.map((t) => (t.overdue ? { ...t, overdue: false } : t)),
  )
}
