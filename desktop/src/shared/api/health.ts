import { useQuery } from '@tanstack/react-query'

import { apiFetch } from './client'
import { useConnection } from './connection'

export interface Health {
  status: 'ok' | 'degraded'
  version: string
  database: 'ok' | 'unavailable' | 'not_configured'
}

export const healthQueryKey = ['system', 'health'] as const

/** Backend and database status, refreshed every 10 s (status bar, settings). */
export function useHealth() {
  const ready = useConnection((s) => s.backend !== null)
  return useQuery({
    queryKey: healthQueryKey,
    queryFn: () => apiFetch<Health>('/health'),
    enabled: ready,
    refetchInterval: 10_000,
    retry: false,
  })
}
