import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Investigation = components['schemas']['InvestigationResponse']
export type Source = components['schemas']['SourceResponse']
export type ParsedSource = components['schemas']['ParsedSourceResponse']
export type Kind = Investigation['kind']
export type Severity = Investigation['severity']
export type Status = Investigation['status']
export type StatusFilter = Status | 'not_closed' | 'all'

export interface Filters {
  kind: Kind | null
  severity: Severity | null
  status: StatusFilter
}

/** Query keys start with the module id, so `Incidents.*` events refresh them (specs/05). */
export const investigationKeys = {
  all: ['incidents'] as const,
  list: (f: Filters) => ['incidents', 'list', f] as const,
  one: (id: string) => ['incidents', 'one', id] as const,
}

export function useInvestigations(filters: Filters) {
  return useQuery({
    queryKey: investigationKeys.list(filters),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/incidents', {
          params: {
            query: {
              kind: filters.kind ?? undefined,
              severity: filters.severity ?? undefined,
              status: filters.status,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  })
}

export function useInvestigation(id: string) {
  return useQuery({
    queryKey: investigationKeys.one(id),
    queryFn: () =>
      unwrap(api().GET('/api/v1/incidents/{item_id}', { params: { path: { item_id: id } } })),
  })
}

/** What a pasted link is, as I type (no network beyond the app). */
export function useParseSource() {
  return useMutation({
    mutationFn: (link: string) =>
      unwrap(api().POST('/api/v1/incidents/sources:parse', { body: { link } })),
  })
}

export interface NewInvestigation {
  source: string | null
  title: string | null
  kind: Kind | null
  severity: Severity | null
}

export function useOpenInvestigation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: NewInvestigation) => unwrap(api().POST('/api/v1/incidents', { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: investigationKeys.all }),
  })
}

function useSaved() {
  const client = useQueryClient()
  return (saved: Investigation) => {
    client.setQueryData(investigationKeys.one(saved.id), saved)
    void client.invalidateQueries({ queryKey: ['incidents', 'list'] })
  }
}

export interface InvestigationEdit {
  title?: string
  kind?: Kind
  severity?: Severity
  notes_md?: string
  status?: Status
}

export function useEditInvestigation(item: Investigation) {
  const saved = useSaved()
  return useMutation({
    mutationFn: (body: InvestigationEdit) =>
      unwrap(
        api().PATCH('/api/v1/incidents/{item_id}', {
          params: { path: { item_id: item.id }, header: { 'if-match': item.version } },
          body,
        }),
      ),
    onSuccess: saved,
  })
}

export function useAddSource(id: string) {
  const saved = useSaved()
  return useMutation({
    mutationFn: (link: string) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/sources', {
          params: { path: { item_id: id } },
          body: { link },
        }),
      ),
    onSuccess: saved,
  })
}

export function useRemoveSource(id: string) {
  const saved = useSaved()
  return useMutation({
    mutationFn: (index: number) =>
      unwrap(
        api().DELETE('/api/v1/incidents/{item_id}/sources/{index}', {
          params: { path: { item_id: id, index } },
        }),
      ),
    onSuccess: saved,
  })
}
