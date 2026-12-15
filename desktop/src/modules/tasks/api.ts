import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type Task = components['schemas']['TaskResponse']
export type TaskStatus = Task['status']
export type Outcome = components['schemas']['OutcomeResponse']
export type OutcomeKind = Outcome['kind']
export type RepoList = components['schemas']['RepoListResponse']
export type Repo = components['schemas']['RepoResponse']
export type RepoChoice = components['schemas']['RepoChoiceRequest']
export type TaskRun = components['schemas']['RunResponse']
export type Plan = components['schemas']['PlanResponse']
export type PlanStep = components['schemas']['PlanStepResponse']
export type PlanEdit = components['schemas']['EditPlanRequest']
export type RunLine = components['schemas']['RunEventResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const taskKeys = {
  all: ['tasks'] as const,
  list: () => ['tasks', 'list'] as const,
  item: (id: string) => ['tasks', 'item', id] as const,
  repos: (taskId: string | null, refresh: boolean) => ['tasks', 'repos', taskId, refresh] as const,
  runs: (ids: string[]) => ['tasks', 'runs', ...ids] as const,
  runLog: (id: string) => ['tasks', 'run-log', id] as const,
}

export function useTasks() {
  return useQuery({
    queryKey: taskKeys.list(),
    queryFn: () => unwrap(api().GET('/api/v1/tasks')),
  })
}

export function useTask(id: string) {
  return useQuery({
    queryKey: taskKeys.item(id),
    queryFn: () =>
      unwrap(api().GET('/api/v1/tasks/{task_id}', { params: { path: { task_id: id } } })),
    // Live events bring the plan; while the planner works, also poll (a missed event).
    refetchInterval: (query) => (query.state.data?.planner_run_id ? 3_000 : false),
  })
}

/** Repos under the root; for a task, best first with the reasons (TSK-FR-02). */
export function useRepos(taskId: string | null, refresh = false) {
  return useQuery({
    queryKey: taskKeys.repos(taskId, refresh),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/tasks/repos', {
          params: { query: { ...(taskId ? { suggest_for: taskId } : {}), refresh } },
        }),
      ),
    staleTime: refresh ? 0 : 30_000,
  })
}

/** The agent runs a task has (Agents tab). Agents' events don't refresh tasks' keys, so
 *  active runs are polled. */
export function useTaskRuns(ids: string[]) {
  return useQuery({
    queryKey: taskKeys.runs(ids),
    queryFn: () =>
      Promise.all(
        ids.map((id) =>
          unwrap(api().GET('/api/v1/agents/runs/{run_id}', { params: { path: { run_id: id } } })),
        ),
      ),
    enabled: ids.length > 0,
    refetchInterval: 5_000,
  })
}

// ----------------------------------------------------------------------------- mutations

function useTaskMutation<V>(mutationFn: (variables: V) => Promise<Task>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: (task) => {
      queryClient.setQueryData(taskKeys.item(task.id), task)
      queryClient.setQueryData<Task[]>(taskKeys.list(), (items) =>
        items?.some((t) => t.id === task.id)
          ? items.map((t) => (t.id === task.id ? task : t))
          : items && [task, ...items],
      )
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: taskKeys.all }),
  })
}

export type NewTask = { jira_key: string } | { title: string; description_md?: string }

export function useCreateTask() {
  return useTaskMutation((body: NewTask) => unwrap(api().POST('/api/v1/tasks', { body })))
}

export function useEditTask() {
  return useTaskMutation(
    ({
      task,
      ...body
    }: {
      task: Task
      title?: string
      description_md?: string
      notes_md?: string
    }) =>
      unwrap(
        api().PATCH('/api/v1/tasks/{task_id}', {
          params: { path: { task_id: task.id }, header: { 'if-match': task.version } },
          body,
        }),
      ),
  )
}

/** Moving a task doesn't check its version: I steer the board (S3.1). The board shows
 *  the move at once and puts the card back if the server says no. */
export function useChangeStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ task, status }: { task: Task; status: TaskStatus }) =>
      unwrap(
        api().POST('/api/v1/tasks/{task_id}:status', {
          params: { path: { task_id: task.id } },
          body: { status },
        }),
      ),
    onMutate: async ({ task, status }) => {
      await queryClient.cancelQueries({ queryKey: taskKeys.list() })
      const before = queryClient.getQueryData<Task[]>(taskKeys.list())
      queryClient.setQueryData<Task[]>(taskKeys.list(), (items) =>
        items?.map((t) => (t.id === task.id ? { ...t, status } : t)),
      )
      return before
    },
    onError: (_error, _variables, before) => {
      if (before) queryClient.setQueryData(taskKeys.list(), before)
    },
    onSuccess: (task) => queryClient.setQueryData(taskKeys.item(task.id), task),
    onSettled: () => queryClient.invalidateQueries({ queryKey: taskKeys.all }),
  })
}

export function useSetRepos() {
  return useTaskMutation(({ task, repos }: { task: Task; repos: RepoChoice[] }) =>
    unwrap(
      api().PUT('/api/v1/tasks/{task_id}/repos', {
        params: { path: { task_id: task.id }, header: { 'if-match': task.version } },
        body: { repos },
      }),
    ),
  )
}

export interface NewOutcome {
  kind: OutcomeKind
  /** The link is shown when empty. */
  title: string
  url?: string | null
  content_md?: string | null
}

export function useAddOutcome() {
  return useTaskMutation(({ taskId, ...body }: NewOutcome & { taskId: string }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/outcomes', {
        params: { path: { task_id: taskId } },
        body,
      }),
    ),
  )
}

export function useRemoveOutcome() {
  return useTaskMutation(({ taskId, outcomeId }: { taskId: string; outcomeId: string }) =>
    unwrap(
      api().DELETE('/api/v1/tasks/{task_id}/outcomes/{outcome_id}', {
        params: { path: { task_id: taskId, outcome_id: outcomeId } },
      }),
    ),
  )
}

// ----------------------------------------------------------------------------- plan (S3.4)

/** *Plan this task*, or *Re-plan with my notes* (M3-D17). */
export function usePlanTask() {
  return useTaskMutation(({ task, notes }: { task: Task; notes?: string }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}:plan', {
        params: { path: { task_id: task.id } },
        body: notes ? { notes } : {},
      }),
    ),
  )
}

export function useEditPlan() {
  return useTaskMutation(({ task, plan }: { task: Task; plan: PlanEdit }) =>
    unwrap(
      api().PUT('/api/v1/tasks/{task_id}/plan', {
        params: { path: { task_id: task.id }, header: { 'if-match': task.version } },
        body: plan,
      }),
    ),
  )
}

export function useApprovePlan() {
  return useTaskMutation((task: Task) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/plan:approve', {
        params: { path: { task_id: task.id }, header: { 'if-match': task.version } },
      }),
    ),
  )
}

/** Stops the planner (the run's own cancel, specs/04). */
export function useCancelRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (runId: string) =>
      unwrap(
        api().POST('/api/v1/agents/runs/{run_id}:cancel', { params: { path: { run_id: runId } } }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: taskKeys.all }),
  })
}

/** The last lines of a run's log, polled while it works (the Plan tab's live view). */
export function useRunLog(runId: string | null) {
  return useQuery({
    queryKey: taskKeys.runLog(runId ?? ''),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/agents/runs/{run_id}/log', {
          params: { path: { run_id: runId ?? '' }, query: { limit: 500 } },
        }),
      ),
    enabled: runId !== null,
    refetchInterval: 2_000,
  })
}
