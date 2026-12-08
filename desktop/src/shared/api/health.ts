import { useQuery } from '@tanstack/react-query'

import { api, unwrap } from './client'
import { useConnection } from './connection'

export const healthQueryKey = ['system', 'health'] as const

/** Backend and database status, refreshed every 10 s (status bar, settings). */
export function useHealth() {
  const ready = useConnection((s) => s.backend !== null)
  return useQuery({
    queryKey: healthQueryKey,
    queryFn: () => unwrap(api().GET('/api/v1/health')),
    enabled: ready,
    refetchInterval: 10_000,
    retry: false,
  })
}
