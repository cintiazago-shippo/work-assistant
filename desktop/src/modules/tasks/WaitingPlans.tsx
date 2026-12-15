import { GitPullRequest, ListChecks } from 'lucide-react'
import { Link } from 'react-router'

import { useTasks } from './api'
import { byUpdated, prReady } from './format'

/** "Waiting for you" items (DSH-FR-02): plans the planner proposed that I haven't approved,
 * and done steps whose draft PR waits for my approval (S3.6). */
export function WaitingPlans() {
  const tasks = useTasks()
  const waiting = (tasks.data ?? [])
    .filter(
      (t) =>
        t.plan &&
        !t.plan.approved_at &&
        !t.planner_run_id &&
        t.status !== 'done' &&
        t.status !== 'cancelled',
    )
    .sort(byUpdated)
  const prs = (tasks.data ?? [])
    .slice()
    .sort(byUpdated)
    .flatMap((task) => prReady(task).map((step) => ({ task, step })))
  return (
    <>
      {prs.map(({ task, step }) => (
        <li
          key={`${task.id}-${step.n}`}
          className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 dark:border-amber-900 dark:bg-amber-950/30"
        >
          <Link to={`/tasks/${task.id}?tab=progress`} className="group flex items-start gap-2">
            <GitPullRequest className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden />
            <span className="min-w-0">
              <span className="block font-medium group-hover:underline">
                PR ready to open · {task.jira?.key ?? task.title} step {step.n}
              </span>
              <span className="block truncate text-xs text-zinc-500">
                {step.pr?.title ?? task.title}
              </span>
            </span>
          </Link>
        </li>
      ))}
      {waiting.map((task) => (
        <li
          key={task.id}
          className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 dark:border-amber-900 dark:bg-amber-950/30"
        >
          <Link to={`/tasks/${task.id}`} className="group flex items-start gap-2">
            <ListChecks className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden />
            <span className="min-w-0">
              <span className="block font-medium group-hover:underline">
                Plan ready to approve · {task.jira?.key ?? task.title}
              </span>
              <span className="block truncate text-xs text-zinc-500">
                {task.plan?.steps.length} steps · {task.title}
              </span>
            </span>
          </Link>
        </li>
      ))}
    </>
  )
}
