import { FolderOpen } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import { type McpServer, type Run, useMcpServers, useProfiles, useStartRun } from './api'

const LAST_REPO = 'wa.agents.lastRepo'

function remembered(): string {
  try {
    return localStorage.getItem(LAST_REPO) ?? ''
  } catch {
    return ''
  }
}

function unavailable(server: McpServer | undefined): string | null {
  if (!server) return 'not set up'
  if (!server.enabled) return 'off'
  if (server.status === 'needs_sign_in') return 'needs sign-in'
  if (server.status === 'failed') return 'check failed'
  if (server.status !== 'connected') return 'checking'
  return null
}

/** MCP servers for the run (M2-D13): the profile's are preselected; any connected one can
 * be added. A chosen server that isn't connected is skipped with a warning in the log. */
function McpServerPicker({
  profileServers,
  chosen,
  onChange,
}: {
  profileServers: string[]
  chosen: string[]
  onChange: (names: string[]) => void
}) {
  const servers = useMcpServers()
  const byName = new Map((servers.data ?? []).map((s) => [s.name, s]))
  const usable = (servers.data ?? []).filter((s) => unavailable(s) === null).map((s) => s.name)
  const names = [...new Set([...usable, ...profileServers, ...chosen])].sort()

  if (names.length === 0) {
    return (
      <p className="text-xs text-zinc-500">
        No MCP servers yet: add them in Settings → Integrations.
      </p>
    )
  }
  return (
    <div role="group" aria-label="MCP servers" className="flex flex-wrap gap-1.5">
      {names.map((name) => {
        const on = chosen.includes(name)
        const server = byName.get(name)
        const why = unavailable(server)
        return (
          <button
            key={name}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? chosen.filter((n) => n !== name) : [...chosen, name])}
            className={cn(
              'h-7 rounded-full border px-2.5 text-xs transition-colors',
              on
                ? 'border-indigo-500 bg-indigo-50 text-indigo-800 dark:bg-indigo-950/50 dark:text-indigo-200'
                : 'border-zinc-300 text-zinc-600 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800',
            )}
          >
            {`${name} · `}
            <span className={why ? 'text-amber-700 dark:text-amber-400' : 'text-zinc-400'}>
              {why ??
                (server?.tools.length === 1 ? '1 tool' : `${server?.tools.length ?? 0} tools`)}
            </span>
          </button>
        )
      })}
    </div>
  )
}

const field =
  'w-full rounded-md border border-zinc-300 bg-transparent px-2 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700'

/** Start a run of a profile (M2-D9): what to do, and where for code profiles. */
export function NewRunForm({
  onStarted,
  onCancel,
}: {
  onStarted: (run: Run) => void
  onCancel: () => void
}) {
  const profiles = useProfiles()
  const start = useStartRun()
  const [profileId, setProfileId] = useState('')
  const [repo, setRepo] = useState(remembered)
  const [title, setTitle] = useState('')
  const [instructions, setInstructions] = useState('')
  /** ``null`` until I change the selection: the profile's servers. */
  const [chosenServers, setChosenServers] = useState<string[] | null>(null)

  const list = profiles.data ?? []
  const profile =
    list.find((p) => p.id === profileId) ?? list.find((p) => p.id === 'general') ?? list[0]
  const needsRepo = profile?.workspace === 'git_worktree'
  const servers = chosenServers ?? profile?.mcp_servers ?? []

  const choose = async () => {
    const folder = await window.workAssistant?.chooseFolder(repo || undefined)
    if (folder) setRepo(folder)
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!profile || !instructions.trim() || (needsRepo && !repo.trim())) return
    if (needsRepo) {
      try {
        localStorage.setItem(LAST_REPO, repo.trim())
      } catch {
        // storage unavailable: only the convenience is lost
      }
    }
    start.mutate(
      {
        profile: profile.id,
        instructions: instructions.trim(),
        title: title.trim() || null,
        repo_path: needsRepo ? repo.trim() : null,
        mcp_servers: servers,
        resume: false,
      },
      { onSuccess: onStarted },
    )
  }

  return (
    <form onSubmit={submit} aria-label="New agent run" className="max-w-2xl space-y-4">
      <h2 className="text-base font-semibold">New agent run</h2>

      <label className="block space-y-1">
        <span className="text-xs font-medium text-zinc-500">Profile</span>
        <select
          value={profile?.id ?? ''}
          onChange={(e) => {
            setProfileId(e.target.value)
            setChosenServers(null)
          }}
          className={`${field} h-8`}
        >
          {list.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        {profile && (
          <span className="block text-xs text-zinc-500">
            {profile.description} Budget {`$${profile.max_cost_usd}`} per run.
          </span>
        )}
      </label>

      {needsRepo && (
        <label className="block space-y-1">
          <span className="text-xs font-medium text-zinc-500">Repository</span>
          <span className="flex gap-2">
            <input
              value={repo}
              onChange={(e) => setRepo(e.target.value)}
              placeholder="~/dev/projects/…"
              required
              className={`${field} h-8 font-mono text-xs`}
            />
            <Button onClick={() => void choose()}>
              <FolderOpen className="size-3.5" aria-hidden /> Choose…
            </Button>
          </span>
          <span className="block text-xs text-zinc-500">
            The agent works in its own git worktree and branch; your checkout is not touched.
          </span>
        </label>
      )}

      {profile && (
        <div className="space-y-1">
          <span className="block text-xs font-medium text-zinc-500">MCP servers</span>
          <McpServerPicker
            profileServers={profile.mcp_servers}
            chosen={servers}
            onChange={setChosenServers}
          />
        </div>
      )}

      <label className="block space-y-1">
        <span className="text-xs font-medium text-zinc-500">Title (optional)</span>
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className={`${field} h-8`}
        />
      </label>

      <label className="block space-y-1">
        <span className="text-xs font-medium text-zinc-500">Instructions</span>
        <textarea
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          required
          rows={7}
          placeholder="What should the agent do? e.g. Fix the flaky test in tests/test_rates.py and open a draft PR."
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) submit(e)
          }}
          className={`${field} py-1.5`}
        />
      </label>

      {start.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {start.error.message}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={start.isPending || !profile}>
          Start run
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}
