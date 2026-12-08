import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Todo = components['schemas']['TodoResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const todoKeys = {
  all: ['todos'] as const,
  list: () => ['todos', 'list'] as const,
}

export function useTodos() {
  return useQuery({
    queryKey: todoKeys.list(),
    queryFn: () => unwrap(api().GET('/api/v1/todos', { params: { query: { view: 'today' } } })),
  })
}

export function useCreateTodo() {
  const queryClient = useQueryClient()
  return useMutation({
    /** Quick-add text: `Review CET-88 !high #reviews @tomorrow` (TOD-FR-01). */
    mutationFn: (text: string) => unwrap(api().POST('/api/v1/todos', { body: { text } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: todoKeys.all }),
  })
}
