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
export type Rating = components['schemas']['ImpactRating']
export type ComplexityLevel = components['schemas']['ImpactLevelResponse']['level']
export type LevelDefinition = components['schemas']['ImpactLevelResponse']
export type Report = components['schemas']['ImpactReportResponse']
export type ReportDelivery = components['schemas']['ImpactReportDelivery']
export type EpicGroup = components['schemas']['ImpactEpicGroup']
export type LevelCounts = components['schemas']['ImpactLevelCounts']
export type Deck = components['schemas']['ImpactDeckResponse']
export type Slide = components['schemas']['ImpactSlide']
export type SlideItem = components['schemas']['ImpactSlideItem']
export type PresenterSettings = components['schemas']['ImpactSettingsResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const impactKeys = {
  all: ['impact'] as const,
  deliveries: (r: Range) => ['impact', 'deliveries', r.from, r.to] as const,
  reviews: (r: Range) => ['impact', 'reviews', r.from, r.to] as const,
  tickets: (r: Range) => ['impact', 'tickets', r.from, r.to] as const,
  summary: (p: PeriodRanges, compare: boolean) =>
    ['impact', 'summary', p.current.from, p.current.to, p.previous.from, compare] as const,
  status: ['impact', 'status'] as const,
  levels: ['impact', 'levels'] as const,
  settings: ['impact', 'settings'] as const,
  whatsNext: (p: PeriodRanges) => ['impact', 'whats-next', p.current.from, p.current.to] as const,
  deck: (p: PeriodRanges, compare: boolean) =>
    ['impact', 'deck', p.current.from, p.current.to, p.previous.from, compare] as const,
  report: (p: PeriodRanges, compare: boolean) =>
    ['impact', 'report', p.current.from, p.current.to, p.previous.from, compare] as const,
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
    // While ratings go, live events refresh the rows; the counts are looked at every 5 s
    refetchInterval: (q) =>
      q.state.data?.running ? 2000 : q.state.data?.rating?.rating ? 5000 : false,
  })
}

export function useRefresh() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/impact:refresh')),
    onSuccess: (status) => queryClient.setQueryData(impactKeys.status, status),
  })
}

/** What each complexity level means (S3.5.3): the same words as the rater's prompt. */
export function useLevels() {
  return useQuery({
    queryKey: impactKeys.levels,
    queryFn: () => unwrap(api().GET('/api/v1/impact/levels')),
    staleTime: Infinity,
  })
}

function refreshLists(queryClient: ReturnType<typeof useQueryClient>) {
  return queryClient.invalidateQueries({
    predicate: (q) => q.queryKey[0] === 'impact' && q.queryKey[1] !== 'levels',
  })
}

/** *Rate* / *Re-rate* one PR or ticket (IMP-FR-05). */
export function useRate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api().POST('/api/v1/impact/deliveries/{item_id}:rate', {
          params: { path: { item_id: id } },
        }),
      ),
    onSettled: () => refreshLists(queryClient),
  })
}

/** My level, or `null` to use the AI's again (IMP-FR-05, M3.5-D19). */
export function useSetMyLevel() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (v: { id: string; level: ComplexityLevel | null; version: number }) =>
      unwrap(
        api().PUT('/api/v1/impact/deliveries/{item_id}/level', {
          params: { path: { item_id: v.id } },
          body: { level: v.level, version: v.version },
        }),
      ),
    onSettled: () => refreshLists(queryClient),
  })
}

/** The page in one call (S3.5.4, IMP-NFR-02). */
export function useReport(period: PeriodRanges, compare: boolean) {
  return useQuery({
    queryKey: impactKeys.report(period, compare),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/impact/report', {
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

/** Pin, hide or note a delivery (IMP-FR-14); fields left out don't change. */
export function useCurate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (v: {
      id: string
      pinned?: boolean
      hidden?: boolean
      note?: string
      version?: number
    }) =>
      unwrap(
        api().PUT('/api/v1/impact/deliveries/{item_id}/curation', {
          params: { path: { item_id: v.id } },
          body: { pinned: v.pinned, hidden: v.hidden, note: v.note, version: v.version },
        }),
      ),
    onSettled: () => refreshLists(queryClient),
  })
}

/** The slides of the period (S3.5.5): present mode draws them; fetched when I press Present. */
export function useDeck(period: PeriodRanges, compare: boolean, enabled: boolean) {
  return useQuery({
    queryKey: impactKeys.deck(period, compare),
    enabled,
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/impact/deck', {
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

/** My name on the slides, and the suggestion (Settings → Impact, M3.5-D27). */
export function usePresenterSettings() {
  return useQuery({
    queryKey: impactKeys.settings,
    queryFn: () => unwrap(api().GET('/api/v1/impact/settings')),
  })
}

export function useSavePresenterName() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (name: string) => unwrap(api().PUT('/api/v1/impact/settings', { body: { name } })),
    onSuccess: (data) => queryClient.setQueryData(impactKeys.settings, data),
  })
}

/** The period's "What's next" (M3.5-D26). */
export function useWhatsNext(period: PeriodRanges) {
  return useQuery({
    queryKey: impactKeys.whatsNext(period),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/impact/whats-next', {
          params: { query: { from: period.current.from, to: period.current.to } },
        }),
      ),
  })
}

export function useSaveWhatsNext(period: PeriodRanges) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (text: string) =>
      unwrap(
        api().PUT('/api/v1/impact/whats-next', {
          params: { query: { from: period.current.from, to: period.current.to } },
          body: { text },
        }),
      ),
    onSuccess: (data) => queryClient.setQueryData(impactKeys.whatsNext(period), data),
  })
}

/** The deck as a PowerPoint file (S3.5.6): the bytes and the name the backend gives it. */
export async function fetchDeckFile(
  period: PeriodRanges,
  compare: boolean,
): Promise<{ name: string; bytes: Uint8Array }> {
  let name = 'Impact.pptx'
  const data = await unwrap(
    api()
      .GET('/api/v1/impact/deck.pptx', {
        params: {
          query: {
            from: period.current.from,
            to: period.current.to,
            compare,
            previous_from: period.previous.from,
            previous_to: period.previous.to,
          },
        },
        parseAs: 'arrayBuffer',
      })
      .then((result) => {
        const header = result.response.headers.get('content-disposition') ?? ''
        name = /filename="([^"]+)"/.exec(header)?.[1] ?? name
        return result
      }),
  )
  return { name, bytes: new Uint8Array(data as ArrayBuffer) }
}
