import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Run = components['schemas']['RunResponse']
export type RunStatus = Run['status']
export type Approval = components['schemas']['ApprovalResponse']
export type RunLine = components['schemas']['RunEventResponse']
export type Profile = components['schemas']['ProfileResponse']
export type AgentsSummary = components['schemas']['SummaryResponse']
export type NewRun = components['schemas']['StartRunRequest']

/** Query keys start with "agents": every `Agents.*` event refreshes them (specs/05). */
export const agentKeys = {
  all: ['agents'] as const,
  runs: () => ['agents', 'runs'] as const,
  run: (id: string) => ['agents', 'run', id] as const,
  log: (id: string) => ['agents', 'log', id] as const,
  waiting: () => ['agents', 'runs', 'waiting'] as const,
  summary: () => ['agents', 'summary'] as const,
  profiles: () => ['agents', 'profiles'] as const,
}

export const ACTIVE: RunStatus[] = ['running', 'waiting_approval']
export const FINISHED: RunStatus[] = ['succeeded', 'failed', 'cancelled', 'interrupted']

export function useRuns() {
  return useQuery({
    queryKey: agentKeys.runs(),
    queryFn: () => unwrap(api().GET('/api/v1/agents/runs', { params: { query: { limit: 50 } } })),
  })
}

/** Runs with approvals waiting for me (dashboard "Waiting for you", DSH-FR-02). */
export function useWaitingRuns() {
  return useQuery({
    queryKey: agentKeys.waiting(),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/agents/runs', {
          params: { query: { status: ['waiting_approval'], limit: 20 } },
        }),
      ),
  })
}

export function useRun(id: string | null) {
  return useQuery({
    queryKey: agentKeys.run(id ?? ''),
    queryFn: () =>
      unwrap(api().GET('/api/v1/agents/runs/{run_id}', { params: { path: { run_id: id ?? '' } } })),
    enabled: id !== null,
  })
}

/** The run's log; refreshed by `Agents.RunLogged` events (one per line). */
export function useRunLog(id: string) {
  return useQuery({
    queryKey: agentKeys.log(id),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/agents/runs/{run_id}/log', {
          params: { path: { run_id: id }, query: { limit: 1000 } },
        }),
      ),
  })
}

export function useAgentsSummary() {
  return useQuery({
    queryKey: agentKeys.summary(),
    queryFn: () => unwrap(api().GET('/api/v1/agents/summary')),
  })
}

export type McpServer = components['schemas']['McpServerResponse']

/** MCP servers set up in Settings → Integrations (key starts with their module's id). */
export function useMcpServers() {
  return useQuery({
    queryKey: ['integrations', 'mcp-servers'],
    queryFn: () => unwrap(api().GET('/api/v1/integrations/mcp-servers')),
  })
}

export function useProfiles() {
  return useQuery({
    queryKey: agentKeys.profiles(),
    queryFn: () => unwrap(api().GET('/api/v1/agents/profiles')),
    staleTime: Infinity,
  })
}

function useRunMutation<V>(mutationFn: (variables: V) => Promise<Run>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: (run) => queryClient.setQueryData(agentKeys.run(run.id), run),
    onSettled: () => queryClient.invalidateQueries({ queryKey: agentKeys.all }),
  })
}

export function useStartRun() {
  return useRunMutation((run: NewRun) => unwrap(api().POST('/api/v1/agents/runs', { body: run })))
}

/** Approve or deny what the agent wants to do (specs/04 §5). */
export function useAnswerApproval() {
  return useRunMutation(
    ({
      runId,
      approvalId,
      approved,
      note,
    }: {
      runId: string
      approvalId: string
      approved: boolean
      note?: string
    }) =>
      unwrap(
        api().POST('/api/v1/agents/runs/{run_id}/approvals/{approval_id}:answer', {
          params: { path: { run_id: runId, approval_id: approvalId } },
          body: { approved, note: note || null },
        }),
      ),
  )
}

export function useRunAction() {
  return useRunMutation(
    ({ runId, action }: { runId: string; action: 'cancel' | 'resume' | 'discard' }) => {
      const params = { params: { path: { run_id: runId } } }
      if (action === 'cancel')
        return unwrap(api().POST('/api/v1/agents/runs/{run_id}:cancel', params))
      if (action === 'resume')
        return unwrap(api().POST('/api/v1/agents/runs/{run_id}:resume', params))
      return unwrap(api().POST('/api/v1/agents/runs/{run_id}:discard', params))
    },
  )
}

export function useSendMessage() {
  return useMutation({
    mutationFn: ({ runId, text }: { runId: string; text: string }) =>
      unwrap(
        api().POST('/api/v1/agents/runs/{run_id}/messages', {
          params: { path: { run_id: runId } },
          body: { text },
        }),
      ),
  })
}
