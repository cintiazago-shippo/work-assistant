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

export type AiReview = components['schemas']['AiReviewResponse']
export type Finding = components['schemas']['FindingResponse']

export function useAiReview(itemId: string | null) {
  const client = useQueryClient()
  const key = [...reviewKeys.all, 'ai', itemId ?? ''] as const
  return useQuery({
    queryKey: key,
    queryFn: async () => {
      const { data, response } = await api().GET('/api/v1/reviews/{item_id}/ai-review', {
        params: { path: { item_id: itemId ?? '' } },
      })
      if (response.status === 404) return null
      if (!data) throw new Error(`AI review: HTTP ${response.status}`)
      // Seen finishing here (e.g. a missed live event): the queue's AI column follows
      const before = client.getQueryData<AiReview | null>(key)
      if (before?.state === 'running' && data.state !== 'running') {
        void client.invalidateQueries({ queryKey: reviewKeys.queue })
      }
      return data
    },
    enabled: itemId !== null,
    // Live events refresh it too; this catches a finish while the panel is open.
    refetchInterval: (q) => (q.state.data?.state === 'running' ? 3_000 : false),
  })
}

function useAiMutation(run: (id: string) => Promise<AiReview>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (review, id) => {
      client.setQueryData([...reviewKeys.all, 'ai', id], review)
      void client.invalidateQueries({ queryKey: reviewKeys.queue })
    },
  })
}

export function useStartAiReview() {
  return useAiMutation((id) =>
    unwrap(
      api().POST('/api/v1/reviews/{item_id}/ai-review', { params: { path: { item_id: id } } }),
    ),
  )
}

export function useCancelAiReview() {
  return useAiMutation((id) =>
    unwrap(
      api().POST('/api/v1/reviews/{item_id}/ai-review:cancel', {
        params: { path: { item_id: id } },
      }),
    ),
  )
}

/** The last lines of a run's log (the agents platform's API), while it runs. */
export function useRunLog(runId: string | null) {
  return useQuery({
    queryKey: [...reviewKeys.all, 'run-log', runId ?? ''] as const,
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/agents/runs/{run_id}/log', {
          params: { path: { run_id: runId ?? '' }, query: { limit: 200 } },
        }),
      ),
    enabled: runId !== null,
    refetchInterval: 2_000,
  })
}

export type Diff = components['schemas']['DiffResponse']
export type DiffFile = components['schemas']['FileResponse']
export type DiffLine = components['schemas']['LineResponse']
export type Draft = components['schemas']['DraftResponse']

const itemKeys = (id: string) => ({
  diff: [...reviewKeys.all, 'diff', id] as const,
  drafts: [...reviewKeys.all, 'drafts', id] as const,
  ai: [...reviewKeys.all, 'ai', id] as const,
})

export function useDiff(itemId: string) {
  return useQuery({
    queryKey: itemKeys(itemId).diff,
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/reviews/{item_id}/diff', { params: { path: { item_id: itemId } } }),
      ),
    staleTime: 60_000,
  })
}

export function useDrafts(itemId: string) {
  return useQuery({
    queryKey: itemKeys(itemId).drafts,
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/reviews/{item_id}/drafts', { params: { path: { item_id: itemId } } }),
      ),
  })
}

/** After a draft or finding change: the drafts, the AI review and the queue's counts. */
function useRefreshItem(itemId: string) {
  const client = useQueryClient()
  return () => {
    void client.invalidateQueries({ queryKey: itemKeys(itemId).drafts })
    void client.invalidateQueries({ queryKey: itemKeys(itemId).ai })
    void client.invalidateQueries({ queryKey: reviewKeys.queue })
  }
}

export interface NewDraft {
  file: string
  line: number | null
  side: 'new' | 'old'
  body: string
  /** The line's text as shown (S5.5 flags the comment if it changes). */
  line_text?: string | null
}

export function useWriteDraft(itemId: string) {
  const refresh = useRefreshItem(itemId)
  return useMutation({
    mutationFn: (draft: NewDraft) =>
      unwrap(
        api().POST('/api/v1/reviews/{item_id}/drafts', {
          params: { path: { item_id: itemId } },
          body: draft,
        }),
      ),
    onSuccess: refresh,
  })
}

export function useEditDraft(itemId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: string }) =>
      unwrap(
        api().PATCH('/api/v1/reviews/{item_id}/drafts/{draft_id}', {
          params: { path: { item_id: itemId, draft_id: id } },
          body: { body },
        }),
      ),
    // Quietly: the editor already shows the text; the list refreshes behind it
    onSuccess: () => void client.invalidateQueries({ queryKey: itemKeys(itemId).drafts }),
  })
}

export function useDiscardDraft(itemId: string) {
  const refresh = useRefreshItem(itemId)
  return useMutation({
    mutationFn: async (id: string) => {
      const { response } = await api().DELETE('/api/v1/reviews/{item_id}/drafts/{draft_id}', {
        params: { path: { item_id: itemId, draft_id: id } },
      })
      if (!response.ok) throw new Error(`Couldn't discard the comment (HTTP ${response.status})`)
    },
    onSuccess: refresh,
  })
}

export function useFindingAction(itemId: string) {
  const refresh = useRefreshItem(itemId)
  return useMutation({
    mutationFn: async ({
      findingId,
      action,
    }: {
      findingId: string
      action: 'accept' | 'dismiss' | 'reopen'
    }): Promise<Draft | null> => {
      const params = { path: { item_id: itemId, finding_id: findingId } }
      if (action === 'accept') {
        const accepted = await unwrap(
          api().POST('/api/v1/reviews/{item_id}/ai-review/findings/{finding_id}:accept', {
            params,
          }),
        )
        return accepted.draft
      }
      const url =
        action === 'dismiss'
          ? '/api/v1/reviews/{item_id}/ai-review/findings/{finding_id}:dismiss'
          : '/api/v1/reviews/{item_id}/ai-review/findings/{finding_id}:reopen'
      await unwrap(api().POST(url, { params }))
      return null
    },
    onSuccess: refresh,
  })
}

// --- posting the review (S5.5, SEC-NFR-16) ----------------------------------------------

export type ReviewEvent = 'COMMENT' | 'APPROVE' | 'REQUEST_CHANGES'
export type Preview = components['schemas']['PreviewResponse']
export type Posted = components['schemas']['PostedResponse']

export interface SubmissionInput {
  event: ReviewEvent
  body: string
  draft_ids: string[]
}

/** What *Post review* would post, with changed lines flagged. Posts nothing. */
export function usePreviewReview(itemId: string) {
  return useMutation({
    mutationFn: (input: SubmissionInput) =>
      unwrap(
        api().POST('/api/v1/reviews/{item_id}/submission:preview', {
          params: { path: { item_id: itemId } },
          body: input,
        }),
      ),
  })
}

/** The only call that posts to GitHub: from the preview's *Post review* button. */
export function usePostReview(itemId: string) {
  const refresh = useRefreshItem(itemId)
  return useMutation({
    mutationFn: (input: SubmissionInput & { head_sha: string; checked_ids: string[] }) =>
      unwrap(
        api().POST('/api/v1/reviews/{item_id}/submission', {
          params: { path: { item_id: itemId } },
          body: input,
        }),
      ),
    onSuccess: refresh,
  })
}
