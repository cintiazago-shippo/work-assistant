import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type ClaudeStatus = components['schemas']['ClaudeStatusResponse']
export type ClaudeTest = components['schemas']['ClaudeTestResponse']

const claudeKey = ['settings', 'claude'] as const

/** Whether agents can reach Claude: token and Claude Code CLI (M2-D1). */
export function useClaudeStatus() {
  return useQuery({
    queryKey: claudeKey,
    queryFn: () => unwrap(api().GET('/api/v1/agents/claude')),
  })
}

export function useSaveClaudeToken() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (token: string) =>
      unwrap(api().PUT('/api/v1/agents/claude/token', { body: { token } })),
    onSuccess: (status) => queryClient.setQueryData(claudeKey, status),
  })
}

export function useRemoveClaudeToken() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api().DELETE('/api/v1/agents/claude/token')),
    onSuccess: (status) => queryClient.setQueryData(claudeKey, status),
  })
}

export function useTestClaude() {
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/agents/claude:test')),
  })
}
