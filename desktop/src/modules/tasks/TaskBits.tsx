import type { Task } from './api'

/** `CET-88 Task`, or *Manual* for a task made by hand. */
export function KeyChip({ task }: { task: Task }) {
  if (!task.jira) {
    return <span className="shrink-0 text-[11px] text-zinc-500">Manual</span>
  }
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap">
      <span className="rounded bg-indigo-50 px-1.5 py-px text-[11px] font-semibold text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
        {task.jira.key}
      </span>
      {task.jira.issue_type && (
        <span className="text-[11px] text-zinc-500">{task.jira.issue_type}</span>
      )}
    </span>
  )
}

export function RepoChips({ task }: { task: Task }) {
  if (task.repos.length === 0) return null
  return (
    <ul aria-label="Repos" className="flex flex-wrap gap-1">
      {task.repos.map((r) => (
        <li
          key={r.path}
          title={`${r.path} · base ${r.base_branch}`}
          className="rounded border border-zinc-200 px-1.5 font-mono text-[11px] text-zinc-600 dark:border-zinc-700 dark:text-zinc-400"
        >
          {r.name}
        </li>
      ))}
    </ul>
  )
}
