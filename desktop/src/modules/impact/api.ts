import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

import type { PeriodRanges, Range } from './periods'

export type Delivery = components['schemas']['ImpactDeliveryResponse']
export type ReviewDone = components['schemas']['ImpactReviewResponse']
export type JiraTicket = components['schemas']['ImpactTicketResponse']
export type Summary = components['schemas']['ImpactSummaryResponse']
export type Numbers = components['schemas']['ImpactNumbersResponse']
export type ImportStatus = components['schemas']['ImpactImportStatusResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const impactKeys = {
  all: ['impact'] as const,
  deliveries: (r: Range) => ['impact', 'deliveries', r.from, r.to] as const,
  reviews: (r: Range) => ['impact', 'reviews', r.from, r.to] as const,
  tickets: (r: Range) => ['impact', 'tickets', r.from, r.to] as const,
  summary: (p: PeriodRanges, compare: boolean) =>
    ['impact', 'summary', p.current.from, p.current.to, p.previous.from, compare] as const,
  status: ['impact', 'status'] as const,
}

const query = (r: Range) => ({ query: { from: r.from, to: r.to } })

export function useDeliveries(range: Range) {
  return useQuery({
    queryKey: impactKeys.deliveries(range),
    queryFn: () => unwrap(api().GET('/api/v1/impact/deliveries', { params: query(range) })),
  })
}

export function useTickets(range: Range) {
  return useQuery({
    queryKey: impactKeys.tickets(range),
    queryFn: () => unwrap(api().GET('/api/v1/impact/tickets', { params: query(range) })),
  })
}

export function useReviews(range: Range) {
  return useQuery({
    queryKey: impactKeys.reviews(range),
    queryFn: () => unwrap(api().GET('/api/v1/impact/reviews', { params: query(range) })),
  })
}

export function useSummary(period: PeriodRanges, compare: boolean) {
  return useQuery({
    queryKey: impactKeys.summary(period, compare),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/impact/summary', {
          params: {
            query: {
              from: period.current.from,
              to: period.current.to,
              compare,
              previous_from: period.previous.from,
              previous_to: period.previous.to,
            },
          },
        }),
      ),
  })
}

/** The import's status; looked at every 2 s while it runs. The lists refresh after each
 * month and at the end, so the current month shows first (M3.5-D9). */
export function useImportStatus() {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: impactKeys.status,
    queryFn: async () => {
      const before = queryClient.getQueryData<ImportStatus>(impactKeys.status)
      const status = await unwrap(api().GET('/api/v1/impact/status'))
      // A month finished (the step moved on) or the run ended: the lists catch up
      if (before?.running && (!status.running || before.step !== status.step)) {
        void queryClient.invalidateQueries({
          predicate: (q) => q.queryKey[0] === 'impact' && q.queryKey[1] !== 'status',
        })
      }
      return status
    },
    refetchInterval: (q) => (q.state.data?.running ? 2000 : false),
  })
}

export function useRefresh() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/impact:refresh')),
    onSuccess: (status) => queryClient.setQueryData(impactKeys.status, status),
  })
}
