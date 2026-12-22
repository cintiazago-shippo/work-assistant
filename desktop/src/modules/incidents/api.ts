import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Investigation = components['schemas']['InvestigationResponse']
export type Source = components['schemas']['SourceResponse']
export type ParsedSource = components['schemas']['ParsedSourceResponse']
export type SourcePreview = components['schemas']['SourcePreviewResponse']
export type Signal = components['schemas']['SignalResponse']
export type SignalKind = Signal['kind']
export type NewSignal = components['schemas']['NewSignalRequest']
export type MySignalKind = NewSignal['kind']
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
  signals: (id: string) => ['incidents', 'signals', id] as const,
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
  root_cause_md?: string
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

/** The source's title and severity for the New investigation dialog (≤ 5 s, S6.2). */
export function usePreviewSource() {
  return useMutation({
    mutationFn: (link: string) =>
      unwrap(api().POST('/api/v1/incidents/sources:preview', { body: { link } })),
  })
}

const COLLECTING = new Set(['pending', 'collecting'])

/** Signals and where each source's read stands; polls while a source is being read. */
export function useSignals(id: string) {
  return useQuery({
    queryKey: investigationKeys.signals(id),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/incidents/{item_id}/signals', { params: { path: { item_id: id } } }),
      ),
    refetchInterval: (query) =>
      query.state.data?.sources.some((s) => COLLECTING.has(s.state)) ? 1500 : false,
  })
}

function useSignalsChanged(id: string) {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: investigationKeys.signals(id) })
}

/** Collect again: every source, or one (`system:key`). */
export function useCollect(id: string) {
  const changed = useSignalsChanged(id)
  return useMutation({
    mutationFn: (ref: string | null) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/sources:collect', {
          params: { path: { item_id: id } },
          body: { ref },
        }),
      ),
    onSuccess: changed,
  })
}

export function useAddSignal(id: string) {
  const changed = useSignalsChanged(id)
  return useMutation({
    mutationFn: (body: NewSignal) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/signals', {
          params: { path: { item_id: id } },
          body,
        }),
      ),
    onSuccess: changed,
  })
}

export function useRemoveSignal(id: string) {
  const changed = useSignalsChanged(id)
  return useMutation({
    mutationFn: (signalId: string) =>
      unwrap(
        api().DELETE('/api/v1/incidents/{item_id}/signals/{signal_id}', {
          params: { path: { item_id: id, signal_id: signalId } },
        }),
      ),
    onSuccess: changed,
  })
}

export function useEditSignal(id: string) {
  const changed = useSignalsChanged(id)
  return useMutation({
    mutationFn: ({
      signalId,
      ...body
    }: {
      signalId: string
      title: string
      body_md: string
      url: string | null
    }) =>
      unwrap(
        api().PATCH('/api/v1/incidents/{item_id}/signals/{signal_id}', {
          params: { path: { item_id: id, signal_id: signalId } },
          body,
        }),
      ),
    onSuccess: changed,
  })
}

// --- the investigator, hypotheses, timeline (S6.3) -----------------------------------------

export type Hypothesis = components['schemas']['HypothesisResponse']
export type Hypotheses = components['schemas']['HypothesesResponse']
export type EvidenceItem = components['schemas']['EvidenceModel']
export type TimelineEntry = components['schemas']['TimelineEntryResponse']
export type InvestigatorRun = components['schemas']['InvestigatorRunResponse']
export type Repos = components['schemas']['ReposResponse']

const analysisKeys = {
  hypotheses: (id: string) => ['incidents', 'hypotheses', id] as const,
  timeline: (id: string) => ['incidents', 'timeline', id] as const,
  runs: (id: string) => ['incidents', 'runs', id] as const,
  repos: (id: string) => ['incidents', 'repos', id] as const,
}

function useAnalysisChanged(id: string) {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: analysisKeys.hypotheses(id) }),
      client.invalidateQueries({ queryKey: analysisKeys.timeline(id) }),
      client.invalidateQueries({ queryKey: investigationKeys.one(id) }),
    ])
}

export function useRepos(id: string) {
  return useQuery({
    queryKey: analysisKeys.repos(id),
    queryFn: () =>
      unwrap(api().GET('/api/v1/incidents/{item_id}/repos', { params: { path: { item_id: id } } })),
  })
}

/** Investigator runs, newest first; polls while one is going. */
export function useRuns(id: string) {
  return useQuery({
    queryKey: analysisKeys.runs(id),
    queryFn: () =>
      unwrap(api().GET('/api/v1/incidents/{item_id}/runs', { params: { path: { item_id: id } } })),
    refetchInterval: (query) =>
      query.state.data?.items.some((r) => r.status === 'running') ? 2000 : false,
  })
}

export function useInvestigate(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (repoPath: string | null) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/runs', {
          params: { path: { item_id: id } },
          body: { repo_path: repoPath },
        }),
      ),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: analysisKeys.runs(id) }),
        client.invalidateQueries({ queryKey: investigationKeys.one(id) }),
      ]),
  })
}

export function useHypotheses(id: string) {
  return useQuery({
    queryKey: analysisKeys.hypotheses(id),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/incidents/{item_id}/hypotheses', {
          params: { path: { item_id: id } },
        }),
      ),
  })
}

export function useAddHypothesis(id: string) {
  const changed = useAnalysisChanged(id)
  return useMutation({
    mutationFn: (body: components['schemas']['NewHypothesisRequest']) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/hypotheses', {
          params: { path: { item_id: id } },
          body,
        }),
      ),
    onSuccess: changed,
  })
}

export function useEditHypothesis(id: string) {
  const changed = useAnalysisChanged(id)
  return useMutation({
    mutationFn: ({
      hypothesis,
      ...body
    }: components['schemas']['EditHypothesisRequest'] & { hypothesis: Hypothesis }) =>
      unwrap(
        api().PATCH('/api/v1/incidents/{item_id}/hypotheses/{hypothesis_id}', {
          params: {
            path: { item_id: id, hypothesis_id: hypothesis.id },
            header: { 'if-match': hypothesis.version },
          },
          body,
        }),
      ),
    onSettled: changed,
  })
}

export function useMarkRootCause(id: string) {
  const changed = useAnalysisChanged(id)
  return useMutation({
    mutationFn: (hypothesisId: string | null) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}:root-cause', {
          params: { path: { item_id: id } },
          body: { hypothesis_id: hypothesisId },
        }),
      ),
    onSuccess: changed,
  })
}

export function useTimeline(id: string) {
  return useQuery({
    queryKey: analysisKeys.timeline(id),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/incidents/{item_id}/timeline', { params: { path: { item_id: id } } }),
      ),
  })
}

export function useAddNote(id: string) {
  const changed = useAnalysisChanged(id)
  return useMutation({
    mutationFn: (body: { what: string; url?: string | null }) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/timeline', {
          params: { path: { item_id: id } },
          body: { what: body.what, url: body.url ?? null },
        }),
      ),
    onSuccess: changed,
  })
}

export function useEditNote(id: string) {
  const changed = useAnalysisChanged(id)
  return useMutation({
    mutationFn: ({ entryId, what }: { entryId: string; what: string }) =>
      unwrap(
        api().PATCH('/api/v1/incidents/{item_id}/timeline/{entry_id}', {
          params: { path: { item_id: id, entry_id: entryId } },
          body: { what },
        }),
      ),
    onSuccess: changed,
  })
}

export function useRemoveNote(id: string) {
  const changed = useAnalysisChanged(id)
  return useMutation({
    mutationFn: (entryId: string) =>
      unwrap(
        api().DELETE('/api/v1/incidents/{item_id}/timeline/{entry_id}', {
          params: { path: { item_id: id, entry_id: entryId } },
        }),
      ),
    onSuccess: changed,
  })
}

/** An agent run's log, for the right panel (the agents platform's API). */
export function useRunLog(runId: string | null) {
  return useQuery({
    queryKey: ['incidents', 'run-log', runId ?? ''] as const,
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

// --- resolve, the fix task, Waiting for you (S6.4) -----------------------------------------

export type WaitingInvestigation = components['schemas']['WaitingInvestigationResponse']

export function useResolve(item: Investigation) {
  const saved = useSaved()
  return useMutation({
    mutationFn: (body: { root_cause_md: string | null; unknown: boolean }) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}:resolve', {
          params: { path: { item_id: item.id }, header: { 'if-match': item.version } },
          body,
        }),
      ),
    onSuccess: saved,
  })
}

export function useCreateFixTask(id: string) {
  const saved = useSaved()
  const client = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/fix-task', { params: { path: { item_id: id } } }),
      ),
    onSuccess: (item) => {
      saved(item)
      void client.invalidateQueries({ queryKey: ['tasks'] })
    },
  })
}

/** *Investigation ready* items (F1): the investigator is done and I haven't marked the cause. */
export function useWaitingInvestigations() {
  return useQuery({
    queryKey: ['incidents', 'waiting'] as const,
    queryFn: () => unwrap(api().GET('/api/v1/incidents/waiting')),
  })
}

// --- the bug reproducer (S6.5) --------------------------------------------------------------

export type Repro = components['schemas']['ReproResponse']

export function useWriteFailingTest(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: {
      repo_path: string
      commit: string | null
      hypothesis_id: string | null
    }) =>
      unwrap(
        api().POST('/api/v1/incidents/{item_id}/repro-runs', {
          params: { path: { item_id: id } },
          body,
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: analysisKeys.runs(id) }),
  })
}
