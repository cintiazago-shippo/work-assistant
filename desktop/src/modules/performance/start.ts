import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { create } from 'zustand'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type StartPanel = components['schemas']['StartPanelResponse']
export type StartDay = components['schemas']['StartDayRequest']
export type OverdueTodo = components['schemas']['OverdueTodoResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const startKeys = { panel: ['performance', 'start'] as const }

/** The start-of-day panel (DSH-FR-07, S4.4). */
export function useStartPanel() {
  return useQuery({
    queryKey: startKeys.panel,
    queryFn: () => unwrap(api().GET('/api/v1/performance/start')),
    staleTime: Infinity, // looked at again on launch, at the day boundary and when opened
  })
}

function useStartMutation<V>(mutationFn: (variables: V) => Promise<StartPanel>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: (panel) => {
      queryClient.setQueryData(startKeys.panel, panel)
      void queryClient.invalidateQueries({ queryKey: ['todos'] })
      void queryClient.invalidateQueries({ queryKey: ['performance', 'goals'] })
      void queryClient.invalidateQueries({ queryKey: ['performance', 'days'] })
    },
  })
}

export function useStartDay() {
  return useStartMutation((body: StartDay) =>
    unwrap(api().POST('/api/v1/performance/start', { body })),
  )
}

export function useSkipStart() {
  return useStartMutation(() => unwrap(api().POST('/api/v1/performance/start:skip')))
}

/** *Skip it* for an earlier day that wasn't closed (M4-D8). */
export function useSkipDay() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (day: string) => {
      const { error, response } = await api().POST('/api/v1/performance/days/{day}:skip', {
        params: { path: { day } },
      })
      if (error !== undefined || !response.ok) throw new Error(`Couldn't skip ${day}`)
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: startKeys.panel })
      void queryClient.invalidateQueries({ queryKey: ['performance', 'days'] })
    },
  })
}

/** Whether the panel is open; the dashboard's *Start day* opens it (DSH-FR-03). */
interface StartOfDayState {
  open: boolean
  /**
   * Closed to go to this page (an earlier day's review, Todos): the panel comes back when I
   * leave it, if the day still isn't started.
   */
  waitingOn: string | null
  show: () => void
  hide: (waitingOn?: string) => void
}

export const useStartOfDay = create<StartOfDayState>((set) => ({
  open: false,
  waitingOn: null,
  show: () => set({ open: true, waitingOn: null }),
  hide: (waitingOn) => set({ open: false, waitingOn: waitingOn ?? null }),
}))

/** N in a goal that reads "Plan at most N todos" (same rule as the backend). */
export function planLimit(titles: string[]): number | null {
  const limits = titles
    .map((t) => /\bplan at most (\d+)\b/i.exec(t)?.[1])
    .filter((n): n is string => n !== undefined)
    .map(Number)
  return limits.length > 0 ? Math.min(...limits) : null
}
