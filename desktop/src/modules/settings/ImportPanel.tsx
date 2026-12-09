import { FolderOpen } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import { type ImportCandidate, useImportMcpServers, useImportPreview } from './integrationsApi'

const home = (path: string) => path.replace(/^\/(Users|home)\/[^/]+/, '~')

function where(c: ImportCandidate): string {
  if (c.scope === 'user') return 'All projects'
  if (c.scope === 'local') return `Project ${home(c.path ?? '')}`
  return `.mcp.json in ${home(c.path ?? '')}`
}

function what(c: ImportCandidate): string {
  if (c.url) return c.url
  return [c.command, ...c.args].join(' ')
}

/** Import from Claude Code (M2-D12): pick servers; their config is copied, secrets go to the
 * Keychain. Importing one again updates it. */
export function ImportPanel({ onDone }: { onDone: () => void }) {
  const [repo, setRepo] = useState<string | null>(null)
  const base = useImportPreview(null, true)
  const withRepo = useImportPreview(repo, repo !== null)
  // A folder that can't be read keeps the list from ~/.claude.json on screen.
  const usedRepo = repo !== null && withRepo.data ? repo : null
  const preview = usedRepo ? withRepo : base
  const importServers = useImportMcpServers()
  const [picked, setPicked] = useState<Record<string, boolean>>({})
  const [names, setNames] = useState<Record<string, string>>({})

  const candidates = preview.data ?? []
  const nameOf = (c: ImportCandidate) => names[c.key] ?? c.name
  const isPicked = (c: ImportCandidate) =>
    c.problems.length === 0 && (picked[c.key] ?? (c.existing_id === null && !c.name_taken))
  const chosen = candidates.filter(isPicked)

  const chooseRepo = async () => {
    const folder = await window.workAssistant?.chooseFolder(repo ?? undefined)
    if (folder) setRepo(folder)
  }

  const submit = () => {
    if (chosen.length === 0) return
    importServers.mutate(
      {
        items: chosen.map((c) => ({ key: c.key, name: nameOf(c) })),
        repo: usedRepo,
      },
      { onSuccess: onDone },
    )
  }

  return (
    <section
      aria-label="Import from Claude Code"
      className="space-y-3 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
    >
      <div className="flex items-start gap-2">
        <div className="flex-1">
          <h3 className="font-medium">Import from Claude Code</h3>
          <p className="text-xs text-zinc-500">
            From ~/.claude.json{usedRepo ? ` and ${home(usedRepo)}/.mcp.json` : ''}. Secrets are
            copied to your Keychain; importing a server again updates it.
          </p>
        </div>
        <Button className="h-7" onClick={() => void chooseRepo()}>
          <FolderOpen className="size-3.5" aria-hidden /> Add a repo’s .mcp.json…
        </Button>
      </div>

      {preview.isPending && <p className="text-zinc-500">Reading Claude Code’s config…</p>}
      {base.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {base.error.message}
        </p>
      )}
      {repo !== null && withRepo.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {withRepo.error.message}
        </p>
      )}
      {preview.data && candidates.length === 0 && (
        <p className="text-zinc-500">No MCP servers found in Claude Code’s config.</p>
      )}

      {candidates.length > 0 && (
        <ul className="divide-y divide-zinc-100 dark:divide-zinc-900">
          {candidates.map((c) => {
            const blocked = c.problems.length > 0
            const clash = c.name_taken && nameOf(c) === c.name
            return (
              <li key={c.key} className={cn('flex gap-3 py-2', blocked && 'opacity-70')}>
                <input
                  type="checkbox"
                  className="mt-1.5"
                  aria-label={`Import ${c.original_name}`}
                  checked={isPicked(c)}
                  disabled={blocked}
                  onChange={(e) => setPicked({ ...picked, [c.key]: e.target.checked })}
                />
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      aria-label={`Name for ${c.original_name}`}
                      value={nameOf(c)}
                      disabled={blocked}
                      onChange={(e) => setNames({ ...names, [c.key]: e.target.value })}
                      className={cn(
                        'h-7 w-40 rounded-md border bg-transparent px-2 font-mono text-xs outline-none focus:border-indigo-500',
                        clash ? 'border-red-400' : 'border-zinc-300 dark:border-zinc-700',
                      )}
                    />
                    <span className="text-xs text-zinc-500">{where(c)}</span>
                    {c.existing_id && (
                      <span className="text-xs text-indigo-600 dark:text-indigo-400">
                        imported — importing again updates it
                      </span>
                    )}
                  </div>
                  <p className="truncate font-mono text-xs text-zinc-500" title={what(c)}>
                    {what(c)}
                  </p>
                  {(c.env_names.length > 0 || c.header_names.length > 0) && (
                    <p className="text-xs text-zinc-500">
                      To the Keychain: {[...c.env_names, ...c.header_names].join(', ')}
                    </p>
                  )}
                  {c.oauth && <p className="text-xs text-zinc-500">Signs in with OAuth.</p>}
                  {clash && (
                    <p className="text-xs text-red-600 dark:text-red-400">
                      Another server is called {c.name}: pick another name.
                    </p>
                  )}
                  {c.problems.map((p) => (
                    <p key={p} className="text-xs text-amber-700 dark:text-amber-400">
                      Can’t import: {p}
                    </p>
                  ))}
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {importServers.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {importServers.error.message}
        </p>
      )}
      <div className="flex gap-2">
        <Button
          variant="primary"
          disabled={chosen.length === 0 || importServers.isPending}
          onClick={submit}
        >
          {chosen.length === 1 ? 'Import 1 server' : `Import ${chosen.length} servers`}
        </Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </section>
  )
}
