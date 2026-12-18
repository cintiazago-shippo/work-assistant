import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Queue = components['schemas']['QueueResponse']
export type ReviewItem = components['schemas']['ReviewItemResponse']

/** Query keys start with the module id, so `Reviews.*` events refresh them (specs/05). */
export const reviewKeys = {
  all: ['reviews'] as const,
  queue: ['reviews', 'queue'] as const,
  snoozed: ['reviews', 'snoozed'] as const,
}

export function useQueue() {
  return useQuery({
    queryKey: reviewKeys.queue,
    queryFn: () => unwrap(api().GET('/api/v1/reviews/queue')),
  })
}

export function useSnoozed(enabled: boolean) {
  return useQuery({
    queryKey: reviewKeys.snoozed,
    queryFn: () => unwrap(api().GET('/api/v1/reviews/queue/snoozed')),
    enabled,
  })
}

/** Every action answers with the new queue: shown at once, the snoozed list refetched. */
function useQueueMutation<T>(run: (arg: T) => Promise<Queue>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (queue) => {
      client.setQueryData(reviewKeys.queue, queue)
      void client.invalidateQueries({ queryKey: reviewKeys.snoozed })
    },
  })
}

export function useRefresh() {
  return useQueueMutation(() => unwrap(api().POST('/api/v1/reviews/queue:refresh')))
}

export type SnoozeChoice =
  { until: string } | { until_tomorrow: true } | { until_new_commits: true }

export function useSnooze() {
  return useQueueMutation(({ id, choice }: { id: string; choice: SnoozeChoice }) =>
    unwrap(
      api().POST('/api/v1/reviews/{item_id}:snooze', {
        params: { path: { item_id: id } },
        body: { until_tomorrow: false, until_new_commits: false, ...choice },
      }),
    ),
  )
}

export function useUnsnooze() {
  return useQueueMutation((id: string) =>
    unwrap(api().POST('/api/v1/reviews/{item_id}:unsnooze', { params: { path: { item_id: id } } })),
  )
}

export type MoveTarget = { before_id: string } | { after_id: string }

export function useMove() {
  return useQueueMutation(({ id, target }: { id: string; target: MoveTarget }) =>
    unwrap(
      api().POST('/api/v1/reviews/{item_id}:move', {
        params: { path: { item_id: id } },
        body: target,
      }),
    ),
  )
}

export function useUnmove() {
  return useQueueMutation((id: string) =>
    unwrap(api().POST('/api/v1/reviews/{item_id}:unmove', { params: { path: { item_id: id } } })),
  )
}
