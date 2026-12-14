import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Goal = components['schemas']['GoalResponse']
export type GoalsOverview = components['schemas']['GoalsOverviewResponse']
export type GoalKind = Goal['kind']
export type PeriodKind = Goal['period']['kind']
export type NewGoal = components['schemas']['CreateGoalRequest']
export type GoalChanges = components['schemas']['EditGoalRequest']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const goalKeys = {
  all: ['performance'] as const,
  overviews: () => ['performance', 'goals'] as const,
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

function useGoalMutation<V, R>(
  mutationFn: (variables: V) => Promise<R>,
  optimistic?: (goal: Goal, variables: V) => Goal | null,
  goalId?: (variables: V) => string,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onMutate: async (variables: V) => {
      if (!optimistic || !goalId) return undefined
      await queryClient.cancelQueries({ queryKey: goalKeys.overviews() })
      const snapshot = queryClient.getQueriesData<GoalsOverview>({
        queryKey: goalKeys.overviews(),
      })
      const id = goalId(variables)
      for (const [key, data] of snapshot) {
        if (!data) continue
        queryClient.setQueryData<GoalsOverview>(key, {
          ...data,
          goals: data.goals.flatMap((g) => {
            if (g.id !== id) return [g]
            const changed = optimistic(g, variables)
            return changed ? [changed] : []
          }),
        })
      }
      return snapshot
    },
    onError: (_error, _variables, snapshot) => {
      for (const [key, data] of snapshot ?? []) queryClient.setQueryData(key, data)
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: goalKeys.all }),
  })
}

export function useCreateGoal() {
  return useGoalMutation((goal: NewGoal) =>
    unwrap(api().POST('/api/v1/performance/goals', { body: goal })),
  )
}

export function useEditGoal() {
  return useGoalMutation(
    ({ goal, changes }: { goal: Goal; changes: GoalChanges }) =>
      unwrap(
        api().PATCH('/api/v1/performance/goals/{goal_id}', {
          params: { path: { goal_id: goal.id }, header: { 'if-match': goal.version } },
          body: changes,
        }),
      ),
    (goal, { changes }) => {
      const target = changes.target ?? goal.target
      return {
        ...goal,
        title: changes.title ?? goal.title,
        target,
        achieved: goal.progress >= target,
      }
    },
    ({ goal }) => goal.id,
  )
}

/** Tick a checkbox goal (`done`) or set a counter goal's `progress` (feels instant). */
export function useGoalProgress() {
  return useGoalMutation(
    ({ goal, done, progress }: { goal: Goal; done?: boolean; progress?: number }) =>
      unwrap(
        api().POST('/api/v1/performance/goals/{goal_id}:progress', {
          params: { path: { goal_id: goal.id } },
          body: done !== undefined ? { done } : { progress: progress ?? 0 },
        }),
      ),
    (goal, { done, progress }) => {
      const value = done !== undefined ? (done ? 1 : 0) : (progress ?? goal.progress)
      return { ...goal, progress: value, achieved: value >= goal.target }
    },
    ({ goal }) => goal.id,
  )
}

/** Undo an archive (S2.9): the goal comes back, recounted if automatic. */
export function useRestoreGoal() {
  return useGoalMutation((goal: Goal) =>
    unwrap(
      api().POST('/api/v1/performance/goals/{goal_id}:restore', {
        params: { path: { goal_id: goal.id } },
      }),
    ),
  )
}

export function useArchiveGoal() {
  return useGoalMutation(
    (goal: Goal) =>
      unwrap(
        api().DELETE('/api/v1/performance/goals/{goal_id}', {
          params: { path: { goal_id: goal.id } },
        }),
      ),
    () => null,
    (goal) => goal.id,
  )
}
