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
export type ContextDoc = components['schemas']['ContextDocResponse']
export type ContextPreview = components['schemas']['ContextPreviewResponse']
export type StepRun = components['schemas']['StepRunResponse']
export type StepStatus = StepRun['status']
export type PullRequest = components['schemas']['PullRequestResponse']
export type Approval = components['schemas']['ApprovalResponse']

/** Query keys start with the module id, so live events refresh them (specs/05). */
export const taskKeys = {
  all: ['tasks'] as const,
  list: () => ['tasks', 'list'] as const,
  item: (id: string) => ['tasks', 'item', id] as const,
  repos: (taskId: string | null, refresh: boolean) => ['tasks', 'repos', taskId, refresh] as const,
  runs: (ids: string[]) => ['tasks', 'runs', ...ids] as const,
  runLog: (id: string) => ['tasks', 'run-log', id] as const,
  preview: (taskId: string, docId: string) => ['tasks', 'context-preview', taskId, docId] as const,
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
    // Live events bring the plan and step changes; while an agent works, also poll (a
    // missed event).
    refetchInterval: (query) =>
      query.state.data?.planner_run_id || query.state.data?.active_run_ids.length ? 3_000 : false,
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

/** *Plan this task*, or *Re-plan with my notes* (M3-D17), with the context documents
 *  ticked for this run (M3-D20; `undefined` = all). */
export function usePlanTask() {
  return useTaskMutation(
    ({ task, notes, contextIds }: { task: Task; notes?: string; contextIds?: string[] }) =>
      unwrap(
        api().POST('/api/v1/tasks/{task_id}:plan', {
          params: { path: { task_id: task.id } },
          body: {
            ...(notes ? { notes } : {}),
            ...(contextIds ? { context_ids: contextIds } : {}),
          },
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

// ----------------------------------------------------------------------------- context (S3.4b)

/** Reads the link now; one that can't be read comes back as an error with why. */
export function useAddContextLink() {
  return useTaskMutation(({ taskId, url }: { taskId: string; url: string }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/context/links', {
        params: { path: { task_id: taskId } },
        body: { url },
      }),
    ),
  )
}

export function useAddContextFile() {
  return useTaskMutation(({ taskId, file }: { taskId: string; file: File }) => {
    const form = new FormData()
    form.append('file', file, file.name)
    return unwrap(
      api().POST('/api/v1/tasks/{task_id}/context/files', {
        params: { path: { task_id: taskId } },
        body: form as unknown as { file: string },
        bodySerializer: () => form,
      }),
    )
  })
}

export function useRemoveContext() {
  return useTaskMutation(({ taskId, docId }: { taskId: string; docId: string }) =>
    unwrap(
      api().DELETE('/api/v1/tasks/{task_id}/context/{doc_id}', {
        params: { path: { task_id: taskId, doc_id: docId } },
      }),
    ),
  )
}

export function useReadContextAgain() {
  const queryClient = useQueryClient()
  const mutation = useTaskMutation(({ taskId, docId }: { taskId: string; docId: string }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/context/{doc_id}:read', {
        params: { path: { task_id: taskId, doc_id: docId } },
      }),
    ),
  )
  return {
    ...mutation,
    mutate: (vars: { taskId: string; docId: string }) =>
      mutation.mutate(vars, {
        onSuccess: () =>
          queryClient.invalidateQueries({ queryKey: taskKeys.preview(vars.taskId, vars.docId) }),
      }),
  }
}

/** What the agent gets for a document. */
export function useContextPreview(taskId: string, docId: string) {
  return useQuery({
    queryKey: taskKeys.preview(taskId, docId),
    queryFn: () =>
      unwrap(
        api().GET('/api/v1/tasks/{task_id}/context/{doc_id}/preview', {
          params: { path: { task_id: taskId, doc_id: docId } },
        }),
      ),
  })
}

// ----------------------------------------------------------------------------- steps (S3.5)

const contextBody = (contextIds?: string[]) => (contextIds ? { context_ids: contextIds } : {})

/** Start (or run again) one step, with the context documents ticked for it (M3-D20). */
export function useStartStep() {
  return useTaskMutation(
    ({ taskId, n, contextIds }: { taskId: string; n: number; contextIds?: string[] }) =>
      unwrap(
        api().POST('/api/v1/tasks/{task_id}/steps/{n}:start', {
          params: { path: { task_id: taskId, n } },
          body: contextBody(contextIds),
        }),
      ),
  )
}

/** *Start all*: the steps not done yet, one after another (M3-D24). */
export function useStartAllSteps() {
  return useTaskMutation(({ taskId, contextIds }: { taskId: string; contextIds?: string[] }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/steps:start-all', {
        params: { path: { task_id: taskId } },
        body: contextBody(contextIds),
      }),
    ),
  )
}

export function useStopSteps() {
  return useTaskMutation((taskId: string) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/steps:stop-queue', {
        params: { path: { task_id: taskId } },
      }),
    ),
  )
}

/** To the running agent, or continuing a finished step (TSK-FR-08, M3-D25). */
export function useFollowUp() {
  return useTaskMutation(
    ({
      taskId,
      n,
      text,
      contextIds,
    }: {
      taskId: string
      n: number
      text: string
      contextIds?: string[]
    }) =>
      unwrap(
        api().POST('/api/v1/tasks/{task_id}/steps/{n}:follow-up', {
          params: { path: { task_id: taskId, n } },
          body: { text, ...contextBody(contextIds) },
        }),
      ),
  )
}

export function useTickCriterion() {
  return useTaskMutation(
    ({ taskId, index, checked }: { taskId: string; index: number; checked: boolean }) =>
      unwrap(
        api().PUT('/api/v1/tasks/{task_id}/plan/criteria/{index}', {
          params: { path: { task_id: taskId, index } },
          body: { checked },
        }),
      ),
  )
}

/** Approve or deny what a step's agent asks (the same answer as on the Agents page). */
export function useAnswerApproval() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      runId,
      approvalId,
      approved,
    }: {
      runId: string
      approvalId: string
      approved: boolean
    }) =>
      unwrap(
        api().POST('/api/v1/agents/runs/{run_id}/approvals/{approval_id}:answer', {
          params: { path: { run_id: runId, approval_id: approvalId } },
          body: { approved },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: taskKeys.all }),
  })
}

// ----------------------------------------------------------------------------- draft PRs (S3.6)

/** My approval of one draft PR, with the title and body as I left them (M3-D28). */
export function useOpenPr() {
  return useTaskMutation(
    ({ taskId, n, title, body }: { taskId: string; n: number; title: string; body: string }) =>
      unwrap(
        api().POST('/api/v1/tasks/{task_id}/steps/{n}/pr:open', {
          params: { path: { task_id: taskId, n } },
          body: { title, body },
        }),
      ),
  )
}

/** *Not now* (M3-D29). */
export function useDismissPr() {
  return useTaskMutation(({ taskId, n }: { taskId: string; n: number }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/steps/{n}/pr:dismiss', {
        params: { path: { task_id: taskId, n } },
      }),
    ),
  )
}

/** *Open PR*: the card again, the branch's changes read again. */
export function useProposePr() {
  return useTaskMutation(({ taskId, n }: { taskId: string; n: number }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/steps/{n}/pr:propose', {
        params: { path: { task_id: taskId, n } },
      }),
    ),
  )
}

// ----------------------------------------------------------------------------- after the PRs (S3.7)

/** *Refresh*: read the task's open PRs from GitHub now (M3-D4). */
export function useSyncPrs() {
  return useTaskMutation((taskId: string) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/prs:sync', { params: { path: { task_id: taskId } } }),
    ),
  )
}

/** My approval of "Retarget #124 to main?" (M3-D32). */
export function useRetargetPr() {
  return useTaskMutation(({ taskId, n }: { taskId: string; n: number }) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}/steps/{n}/pr:retarget', {
        params: { path: { task_id: taskId, n } },
      }),
    ),
  )
}

/** *Rebase onto main*: a follow-up to the step's implementer (M3-D33). */
export function useRebaseStep() {
  return useTaskMutation(
    ({ taskId, n, contextIds }: { taskId: string; n: number; contextIds?: string[] }) =>
      unwrap(
        api().POST('/api/v1/tasks/{task_id}/steps/{n}:rebase', {
          params: { path: { task_id: taskId, n } },
          body: contextIds ? { context_ids: contextIds } : {},
        }),
      ),
  )
}

/** *Not yet* on "All PRs merged — mark done?". */
export function useDismissDone() {
  return useTaskMutation((taskId: string) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}:dismiss-done', { params: { path: { task_id: taskId } } }),
    ),
  )
}

/** After I confirm: its worktrees and merged local branches (TSK-FR-14, M3-D34). */
export function useCleanUp() {
  return useTaskMutation((taskId: string) =>
    unwrap(
      api().POST('/api/v1/tasks/{task_id}:cleanup', { params: { path: { task_id: taskId } } }),
    ),
  )
}

/** Where a task came from (S6.4): the investigation behind a fix task, for its link. */
export function useOriginLabel(task: Task) {
  const origin = task.origin
  const investigation = origin?.module === 'incidents' ? origin.id : null
  return useQuery({
    queryKey: ['tasks', 'origin', investigation ?? ''] as const,
    queryFn: async () => {
      const item = await unwrap(
        api().GET('/api/v1/incidents/{item_id}', {
          params: { path: { item_id: investigation ?? '' } },
        }),
      )
      return { to: `/incidents/${item.id}`, label: `From investigation #${item.number}` }
    },
    enabled: investigation !== null,
    retry: false,
  })
}
