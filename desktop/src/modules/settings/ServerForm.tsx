import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/shared/ui/Button'

import { joinArgs, splitArgs } from './args'
import {
  type McpServer,
  type SecretField,
  useAddMcpServer,
  useUpdateMcpServer,
} from './integrationsApi'

const field =
  'w-full rounded-md border border-zinc-300 bg-transparent px-2 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700'

type Kind = 'stdio' | 'http' | 'sse'

interface SecretRow {
  key: number
  name: string
  value: string
  /** Already in the Keychain: an empty value keeps it. */
  saved: boolean
}

let nextKey = 0
const rows = (names: string[] = []): SecretRow[] =>
  names.map((name) => ({ key: nextKey++, name, value: '', saved: true }))

function SecretRows({
  label,
  placeholder,
  value,
  onChange,
}: {
  label: string
  placeholder: string
  value: SecretRow[]
  onChange: (rows: SecretRow[]) => void
}) {
  const set = (key: number, patch: Partial<SecretRow>) =>
    onChange(value.map((r) => (r.key === key ? { ...r, ...patch } : r)))
  return (
    <fieldset className="space-y-1.5">
      <legend className="text-xs font-medium text-zinc-500">{label}</legend>
      {value.map((row) => (
        <div key={row.key} className="flex gap-2">
          <input
            aria-label={`${label}: name`}
            value={row.name}
            onChange={(e) => set(row.key, { name: e.target.value, saved: false })}
            placeholder={placeholder}
            className={`${field} h-8 w-48 flex-none font-mono text-xs`}
          />
          <input
            type="password"
            autoComplete="off"
            aria-label={`${label}: value of ${row.name || 'new'}`}
            value={row.value}
            onChange={(e) => set(row.key, { value: e.target.value })}
            placeholder={row.saved ? '•••••••• saved — type to replace' : 'value'}
            className={`${field} h-8 font-mono text-xs`}
          />
          <Button
            variant="ghost"
            className="px-2"
            aria-label={`Remove ${row.name || 'row'}`}
            onClick={() => onChange(value.filter((r) => r.key !== row.key))}
          >
            <X className="size-3.5" aria-hidden />
          </Button>
        </div>
      ))}
      <Button
        variant="ghost"
        className="h-7 px-2 text-xs"
        onClick={() => onChange([...value, { key: nextKey++, name: '', value: '', saved: false }])}
      >
        <Plus className="size-3.5" aria-hidden /> Add
      </Button>
    </fieldset>
  )
}

function secrets(list: SecretRow[]): SecretField[] {
  return list
    .filter((r) => r.name.trim())
    .map((r) => ({ name: r.name.trim(), value: r.saved && !r.value ? null : r.value }))
}

/** Add an MCP server by hand, or edit one (secret values go to the Keychain). */
export function ServerForm({ server, onDone }: { server?: McpServer; onDone: () => void }) {
  const add = useAddMcpServer()
  const update = useUpdateMcpServer()
  const [name, setName] = useState(server?.name ?? '')
  const [kind, setKind] = useState<Kind>(server?.transport ?? 'stdio')
  const [command, setCommand] = useState(server?.command ?? '')
  const [args, setArgs] = useState(joinArgs(server?.args ?? []))
  const [url, setUrl] = useState(server?.url ?? '')
  const [env, setEnv] = useState(() => rows(server?.env_names))
  const [headers, setHeaders] = useState(() => rows(server?.header_names))
  const [readOnly, setReadOnly] = useState(server?.read_only ?? false)
  const local = kind === 'stdio'
  const mutation = server ? update : add

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const body = {
      name: name.trim(),
      transport: kind,
      command: local ? command.trim() : null,
      args: local ? splitArgs(args) : [],
      url: local ? null : url.trim(),
      env: local ? secrets(env) : [],
      headers: local ? [] : secrets(headers),
      // Sign-in is detected by the server's check (a 401); S2.5 adds the sign-in itself.
      oauth: local ? false : (server?.oauth ?? false),
      // M2-D17: only streamable HTTP servers can be read-only (they go through the proxy).
      read_only: kind === 'http' && readOnly,
    }
    if (server)
      update.mutate({ id: server.id, version: server.version, ...body }, { onSuccess: onDone })
    else add.mutate(body, { onSuccess: onDone })
  }

  return (
    <form
      onSubmit={submit}
      aria-label={server ? `Edit ${server.name}` : 'Add MCP server'}
      className="space-y-3 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
    >
      <div className="flex gap-3">
        <label className="block flex-1 space-y-1">
          <span className="text-xs font-medium text-zinc-500">Name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            placeholder="newrelic"
            className={`${field} h-8 font-mono text-xs`}
          />
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium text-zinc-500">Kind</span>
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value as Kind)}
            className={`${field} h-8`}
          >
            <option value="stdio">Local command (stdio)</option>
            <option value="http">Remote (streamable HTTP)</option>
            <option value="sse">Remote (SSE)</option>
          </select>
        </label>
      </div>

      {local ? (
        <>
          <label className="block space-y-1">
            <span className="text-xs font-medium text-zinc-500">Command</span>
            <input
              value={command}
              onChange={(e) => setCommand(e.target.value)}
              required
              placeholder="npx"
              className={`${field} h-8 font-mono text-xs`}
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium text-zinc-500">Arguments</span>
            <input
              value={args}
              onChange={(e) => setArgs(e.target.value)}
              placeholder='-y @acme/mcp-server --region "us east"'
              className={`${field} h-8 font-mono text-xs`}
            />
          </label>
          <SecretRows
            label="Environment variables"
            placeholder="API_KEY"
            value={env}
            onChange={setEnv}
          />
        </>
      ) : (
        <>
          <label className="block space-y-1">
            <span className="text-xs font-medium text-zinc-500">URL</span>
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              required
              placeholder="https://mcp.example.com/mcp"
              className={`${field} h-8 font-mono text-xs`}
            />
          </label>
          <SecretRows label="Headers" placeholder="Api-Key" value={headers} onChange={setHeaders} />
          {kind === 'http' && (
            <label className="flex items-start gap-2 text-xs">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={readOnly}
                onChange={(e) => setReadOnly(e.target.checked)}
              />
              <span>
                <span className="font-medium">Read-only for agent runs</span>
                <span className="block text-zinc-500">
                  Runs can use only tools that read; anything that creates, edits, comments or
                  deletes is refused.
                </span>
              </span>
            </label>
          )}
        </>
      )}
      <p className="text-xs text-zinc-500">
        Values are kept in your macOS Keychain. Keys and tokens go here, not in the command,
        arguments or URL.
      </p>

      {mutation.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {mutation.error.message}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={mutation.isPending}>
          {server ? 'Save' : 'Add server'}
        </Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </form>
  )
}
