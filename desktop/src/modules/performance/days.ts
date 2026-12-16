import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Day = components['schemas']['DayResponse']
export type DaySummary = components['schemas']['DaySummaryResponse']
export type TodoItem = components['schemas']['TodoItemResponse']
export type TopItem = components['schemas']['TopItemModel']
export type Choice = components['schemas']['ChoiceModel']
export type ChoiceKind = Choice['kind']
export type DayChanges = components['schemas']['EditDayRequest']
export type Suggestion = components['schemas']['SuggestionResponse']
export type Fact = components['schemas']['FactResponse']
export type History = components['schemas']['HistoryResponse']
export type HistoryRow = components['schemas']['HistoryRowResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const dayKeys = {
  all: ['performance', 'days'] as const,
  day: (date: string) => ['performance', 'days', date] as const,
  history: (month: string) => ['performance', 'days', 'history', month] as const,
}

/** A work day and its review; `date` is `YYYY-MM-DD` or `today` (S4.1, S4.2). */
export function useDay(date: string) {
  return useQuery({
    queryKey: dayKeys.day(date),
    queryFn: () =>
      unwrap(api().GET('/api/v1/performance/days/{day}', { params: { path: { day: date } } })),
    // While the day coach writes suggestions, look again until they arrive (S4.3).
    refetchInterval: (query) => (query.state.data?.coach.status === 'running' ? 1500 : false),
  })
}

export function useHistory(month: string) {
  return useQuery({
    queryKey: dayKeys.history(month),
    queryFn: () => unwrap(api().GET('/api/v1/performance/days', { params: { query: { month } } })),
  })
}

function useDayMutation<V>(date: string, mutationFn: (variables: V) => Promise<Day>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: (day) => {
      queryClient.setQueryData(dayKeys.day(date), day)
      if (date === 'today') queryClient.setQueryData(dayKeys.day(day.date), day)
      void queryClient.invalidateQueries({ queryKey: ['performance', 'days', 'history'] })
    },
  })
}

/** Reflections, energy and top 3 (saved as I type, M4-D9). */
export function useEditDay(date: string) {
  return useDayMutation(date, ({ changes, version }: { changes: DayChanges; version?: number }) =>
    unwrap(
      api().PATCH('/api/v1/performance/days/{day}', {
        params: {
          path: { day: date },
          header: version === undefined ? {} : { 'if-match': version },
        },
        body: changes,
      }),
    ),
  )
}

export function useChooseTodo(date: string) {
  return useDayMutation(date, ({ todoId, choice }: { todoId: string; choice: Choice }) =>
    unwrap(
      api().PUT('/api/v1/performance/days/{day}/todos/{todo_id}/choice', {
        params: { path: { day: date, todo_id: todoId } },
        body: choice,
      }),
    ),
  )
}

export function useCloseDay(date: string) {
  const queryClient = useQueryClient()
  const mutation = useDayMutation(date, () =>
    unwrap(api().POST('/api/v1/performance/days/{day}:close', { params: { path: { day: date } } })),
  )
  return {
    ...mutation,
    mutate: (options?: { onSuccess?: (day: Day) => void }) =>
      mutation.mutate(undefined, {
        onSuccess: (day) => {
          // Moved, dropped and new todos: the todos module's lists change too.
          void queryClient.invalidateQueries({ queryKey: ['todos'] })
          options?.onSuccess?.(day)
        },
      }),
  }
}

export function useReopenDay(date: string) {
  return useDayMutation(date, () =>
    unwrap(
      api().POST('/api/v1/performance/days/{day}:reopen', { params: { path: { day: date } } }),
    ),
  )
}

export function useRefreshGitHub() {
  return useDayMutation('today', () =>
    unwrap(api().POST('/api/v1/performance/days/today:refresh-github')),
  )
}

/** *Regenerate* (S4.3): 3 runs and $0.20 a day, then rules. */
export function useRunCoach(date: string) {
  return useDayMutation(date, () =>
    unwrap(
      api().POST('/api/v1/performance/days/{day}/coach:run', { params: { path: { day: date } } }),
    ),
  )
}

export function useAddSuggestion(date: string) {
  const queryClient = useQueryClient()
  const mutation = useDayMutation(date, (id: string) =>
    unwrap(
      api().POST('/api/v1/performance/days/{day}/suggestions/{suggestion_id}:add', {
        params: { path: { day: date, suggestion_id: id } },
      }),
    ),
  )
  return {
    ...mutation,
    mutate: (id: string) =>
      mutation.mutate(id, {
        onSuccess: () => {
          void queryClient.invalidateQueries({ queryKey: ['todos'] })
          void queryClient.invalidateQueries({ queryKey: ['performance', 'goals'] })
        },
      }),
  }
}

export function useDismissSuggestion(date: string) {
  return useDayMutation(date, (id: string) =>
    unwrap(
      api().POST('/api/v1/performance/days/{day}/suggestions/{suggestion_id}:dismiss', {
        params: { path: { day: date, suggestion_id: id } },
      }),
    ),
  )
}
