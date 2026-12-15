import { FolderGit2, RefreshCw } from 'lucide-react'
import { useState } from 'react'

import { ApiError } from '@/shared/api/client'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import { type Repo, type Task, useRepos, useSetRepos } from './api'

export const MAX_REPOS = 5

interface Picked {
  path: string
  base_branch: string
}

/**
 * Choose up to 5 repos for a task (TSK-FR-02): suggestions first with their reasons, a
 * search over the rest, the base branch per repo. Shared by the New task dialog and the
 * task's header.
 */
export function RepoPicker({
  task,
  onSaved,
  onCancel,
  cancelLabel = 'Cancel',
}: {
  task: Task
  onSaved: (task: Task) => void
  onCancel: () => void
  cancelLabel?: string
}) {
  const [refresh, setRefresh] = useState(false)
  const repos = useRepos(task.id, refresh)
  const save = useSetRepos()
  const [search, setSearch] = useState('')
  const [picked, setPicked] = useState<Picked[]>(() =>
    task.repos.map((r) => ({ path: r.path, base_branch: r.base_branch })),
  )

  const toggle = (repo: Repo) =>
    setPicked((current) =>
      current.some((p) => p.path === repo.path)
        ? current.filter((p) => p.path !== repo.path)
        : current.length >= MAX_REPOS
          ? current
          : [...current, { path: repo.path, base_branch: repo.base_branch }],
    )
  const setBranch = (path: string, base_branch: string) =>
    setPicked((current) => current.map((p) => (p.path === path ? { ...p, base_branch } : p)))

  const submit = () =>
    save.mutate(
      {
        task,
        repos: picked.map((p) => ({ path: p.path, base_branch: p.base_branch.trim() || null })),
      },
      { onSuccess: onSaved },
    )

  const text = search.trim().toLowerCase()
  const shown = (repos.data?.repos ?? []).filter(
    (r) => !text || r.name.toLowerCase().includes(text) || r.path.toLowerCase().includes(text),
  )
  const suggested = shown.filter((r) => r.score > 0)
  const rest = shown.filter((r) => r.score === 0)

  const row = (repo: Repo) => {
    const choice = picked.find((p) => p.path === repo.path)
    const full = !choice && picked.length >= MAX_REPOS
    return (
      <li key={repo.path} className="flex items-start gap-2.5 px-3 py-2">
        <input
          type="checkbox"
          aria-label={repo.name}
          checked={!!choice}
          disabled={full}
          onChange={() => toggle(repo)}
          className="mt-0.5 size-4 accent-indigo-600"
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <span className="font-medium">{repo.name}</span>
            <span className="truncate text-xs text-zinc-400" title={repo.path}>
              {repo.remote ?? repo.path}
            </span>
          </div>
          {repo.reasons.length > 0 && (
            <p className="text-xs text-indigo-700 dark:text-indigo-300">
              {repo.reasons.join(' · ')}
            </p>
          )}
        </div>
        {choice ? (
          <label className="flex items-center gap-1 text-xs text-zinc-500">
            base
            <input
              aria-label={`Base branch for ${repo.name}`}
              value={choice.base_branch}
              onChange={(e) => setBranch(repo.path, e.target.value)}
              className="h-6 w-28 rounded border border-zinc-300 bg-transparent px-1.5 font-mono text-xs outline-none focus:border-indigo-500 dark:border-zinc-700"
            />
          </label>
        ) : (
          <span className="font-mono text-xs text-zinc-400">{repo.base_branch}</span>
        )}
      </li>
    )
  }

  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <input
          aria-label="Search repos"
          placeholder="Search repos…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="h-8 flex-1 rounded-md border border-zinc-300 bg-transparent px-2.5 outline-none focus:border-indigo-500 dark:border-zinc-700"
        />
        <Button
          variant="ghost"
          onClick={() => (refresh ? void repos.refetch() : setRefresh(true))}
          disabled={repos.isFetching}
          aria-label="Rescan repos"
        >
          <RefreshCw className={cn('size-3.5', repos.isFetching && 'animate-spin')} aria-hidden />
          Rescan
        </Button>
      </div>

      {repos.isPending && <p className="py-6 text-center text-zinc-500">Looking for repos…</p>}
      {repos.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Could not list repos: {repos.error.message}
        </p>
      )}
      {repos.isSuccess && repos.data.repos.length === 0 && (
        <div className="flex flex-col items-center gap-1 py-6 text-center text-zinc-500">
          <FolderGit2 className="size-5" aria-hidden />
          <p>
            No repos found in <span className="font-mono">{repos.data.root}</span>
            {repos.data.root_exists ? '' : " (the folder doesn't exist)"}.
          </p>
          <p className="text-xs">Clone one there and press Rescan, or set WA_REPOS_ROOT.</p>
        </div>
      )}
      {repos.isSuccess && repos.data.repos.length > 0 && (
        <div className="max-h-80 overflow-y-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
          {suggested.length > 0 && (
            <>
              <h3 className="px-3 pt-2 text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
                Suggested
              </h3>
              <ul aria-label="Suggested repos">{suggested.map(row)}</ul>
            </>
          )}
          {rest.length > 0 && (
            <>
              <h3 className="px-3 pt-2 text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
                {suggested.length > 0 ? 'Other repos' : 'Repos'}
              </h3>
              <ul aria-label="Other repos">{rest.map(row)}</ul>
            </>
          )}
          {shown.length === 0 && <p className="p-3 text-zinc-500">No repo matches “{search}”.</p>}
        </div>
      )}

      {save.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          {save.error instanceof ApiError && save.error.problem.status === 412
            ? 'The task changed elsewhere. Close and open it again.'
            : save.error.message}
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-zinc-500">
          {picked.length} of {MAX_REPOS} chosen
        </span>
        <div className="flex gap-2">
          <Button variant="ghost" onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button variant="primary" onClick={submit} disabled={save.isPending}>
            Save repos
          </Button>
        </div>
      </div>
    </div>
  )
}
