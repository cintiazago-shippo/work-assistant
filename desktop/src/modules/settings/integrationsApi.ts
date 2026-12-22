import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type McpServer = components['schemas']['McpServerResponse']
export type NewMcpServer = components['schemas']['AddServerRequest']
export type McpServerChanges = components['schemas']['UpdateServerRequest']
export type SecretField = components['schemas']['SecretField']
export type ImportCandidate = components['schemas']['ImportCandidateResponse']
export type ImportRequest = components['schemas']['ImportServersRequest']

/** Keys start with the backend module's id, so `Integrations.*` events refresh them. */
export const integrationKeys = {
  all: ['integrations'] as const,
  servers: () => ['integrations', 'mcp-servers'] as const,
  preview: (repo: string | null) => ['integrations', 'import-preview', repo ?? ''] as const,
}

export function useMcpServers() {
  return useQuery({
    queryKey: integrationKeys.servers(),
    queryFn: () => unwrap(api().GET('/api/v1/integrations/mcp-servers')),
  })
}

function useServerMutation<V, R>(mutationFn: (variables: V) => Promise<R>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSettled: () => queryClient.invalidateQueries({ queryKey: integrationKeys.servers() }),
  })
}

export function useAddMcpServer() {
  return useServerMutation((body: NewMcpServer) =>
    unwrap(api().POST('/api/v1/integrations/mcp-servers', { body })),
  )
}

export function useUpdateMcpServer() {
  return useServerMutation(
    ({ id, version, ...body }: McpServerChanges & { id: string; version: number }) =>
      unwrap(
        api().PATCH('/api/v1/integrations/mcp-servers/{server_id}', {
          params: { path: { server_id: id }, header: { 'if-match': version } },
          body,
        }),
      ),
  )
}

export function useRemoveMcpServer() {
  return useServerMutation((id: string) =>
    unwrap(
      api().DELETE('/api/v1/integrations/mcp-servers/{server_id}', {
        params: { path: { server_id: id } },
      }),
    ),
  )
}

export function useCheckMcpServer() {
  return useServerMutation((id: string) =>
    unwrap(
      api().POST('/api/v1/integrations/mcp-servers/{server_id}:check', {
        params: { path: { server_id: id } },
      }),
    ),
  )
}

/** What Claude Code has (~/.claude.json, and a repo's .mcp.json when given). */
export function useImportPreview(repo: string | null, enabled: boolean) {
  return useQuery({
    queryKey: integrationKeys.preview(repo),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/integrations/mcp-servers/import-preview', {
          params: { query: repo ? { repo } : {} },
        }),
      ),
    enabled,
    staleTime: 0,
    retry: false,
  })
}

export function useImportMcpServers() {
  return useServerMutation((body: ImportRequest) =>
    unwrap(api().POST('/api/v1/integrations/mcp-servers:import', { body })),
  )
}

/** Start signing in (M2-D11): the URL to open in the browser, or null if none is needed. */
export function useSignIn() {
  return useServerMutation((id: string) =>
    unwrap(
      api().POST('/api/v1/integrations/mcp-servers/{server_id}:sign-in', {
        params: { path: { server_id: id } },
      }),
    ),
  )
}

export function useCancelSignIn() {
  return useServerMutation((id: string) =>
    unwrap(
      api().POST('/api/v1/integrations/mcp-servers/{server_id}:cancel-sign-in', {
        params: { path: { server_id: id } },
      }),
    ),
  )
}

export function useSignOut() {
  return useServerMutation((id: string) =>
    unwrap(
      api().POST('/api/v1/integrations/mcp-servers/{server_id}:sign-out', {
        params: { path: { server_id: id } },
      }),
    ),
  )
}

export type GitHubStatus = components['schemas']['GitHubStatusResponse']

/** The gh login and the github MCP server (S2.6). */
export function useGitHubStatus() {
  return useQuery({
    queryKey: ['integrations', 'github'],
    queryFn: () => unwrap(api().GET('/api/v1/integrations/github')),
  })
}

export function useConnectGitHub() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/integrations/github:connect')),
    onSettled: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

export type AtlassianStatus = components['schemas']['AtlassianStatusResponse']

/** The Jira site and the atlassian MCP server (S2.7). */
export function useAtlassianStatus() {
  return useQuery({
    queryKey: ['integrations', 'atlassian'],
    queryFn: () => unwrap(api().GET('/api/v1/integrations/atlassian')),
  })
}

export function useConnectAtlassian() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/integrations/atlassian:connect')),
    onSettled: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

/** The app's own MCP server (S2.8, M2-D18). */
export function useAppMcpServer() {
  return useQuery({
    queryKey: ['mcp_server'],
    queryFn: () => unwrap(api().GET('/api/v1/mcp_server')),
  })
}

/** The Claude Code commands; the HTTP one carries the token, so it's fetched on demand. */
export function useClaudeCodeCommands() {
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/mcp_server:claude-code-commands')),
  })
}

export function useRegenerateAppMcpToken() {
  return useMutation({
    mutationFn: () => unwrap(api().POST('/api/v1/mcp_server/token:regenerate')),
  })
}

export type IncidentSource = components['schemas']['IncidentSourceResponse']

/** New Relic, incident.io and Slack for Incidents (S6.2): read-only MCP connections. */
export function useIncidentSources() {
  return useQuery({
    queryKey: ['integrations', 'incident-sources'],
    queryFn: () => unwrap(api().GET('/api/v1/integrations/incident-sources')),
  })
}

export function useConnectIncidentSource() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      system,
      client_id,
      client_secret,
      api_key,
    }: {
      system: IncidentSource['system']
      client_id?: string
      client_secret?: string
      api_key?: string
    }) =>
      unwrap(
        api().POST('/api/v1/integrations/incident-sources/{system}:connect', {
          params: { path: { system } },
          body: {
            client_id: client_id ?? null,
            client_secret: client_secret ?? null,
            api_key: api_key ?? null,
          },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}
