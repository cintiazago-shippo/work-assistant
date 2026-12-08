import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type {{Entity}} = components['schemas']['{{Entity}}Response']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const {{entity_camel}}Keys = {
  all: ['{{module}}'] as const,
  list: () => ['{{module}}', 'list'] as const,
}

export function use{{Module}}() {
  return useQuery({
    queryKey: {{entity_camel}}Keys.list(),
    queryFn: () => unwrap(api().GET('/api/v1/{{module}}')),
  })
}

export function useCreate{{Entity}}() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (title: string) => unwrap(api().POST('/api/v1/{{module}}', { body: { title } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: {{entity_camel}}Keys.all }),
  })
}
