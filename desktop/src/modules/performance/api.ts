import { useQuery } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Goal = components['schemas']['GoalResponse']
export type GoalsOverview = components['schemas']['GoalsOverviewResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const goalKeys = {
  all: ['performance'] as const,
  overview: (day: string | null) => ['performance', 'goals', day] as const,
}

/** Goals of the day, week and month containing `day` (default today). */
export function useGoals(day: string | null = null) {
  return useQuery({
    queryKey: goalKeys.overview(day),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/performance/goals', {
          params: { query: day ? { date: day } : {} },
        }),
      ),
  })
}
