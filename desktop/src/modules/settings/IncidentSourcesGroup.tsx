import { Check, Siren } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { StatusDot, type Tone } from '@/shared/ui/StatusDot'

import {
  type IncidentSource,
  useConnectIncidentSource,
  useIncidentSources,
} from './integrationsApi'

const FIELD =
  'h-7 rounded-md border border-zinc-300 bg-transparent px-2 text-xs outline-none focus:border-indigo-500 dark:border-zinc-700'

function status(source: IncidentSource): { tone: Tone; label: string } | null {
  const server = source.server
  if (!server?.enabled) return null
  const name = server.name
  switch (server.status) {
    case 'connected':
      return { tone: 'ok', label: 'Connected' }
    case 'needs_sign_in':
      return { tone: 'warn', label: `Sign in needed — use Sign in on the ${name} server below` }
    case 'failed':
      return { tone: 'error', label: `Not working — see the ${name} server below` }
    default:
      return { tone: 'idle', label: 'Checking…' }
  }
}

/** Incident sources (S6.2, P1): the read-only servers Incidents reads, connected here by
 * hand. Each one signs in like any OAuth server, in the list below. */
export function IncidentSourcesGroup() {
  const sources = useIncidentSources()
  return (
    <section aria-label="Incident sources" className="space-y-2">
      <h3 className="pt-2 text-xs font-semibold tracking-wide text-zinc-500 uppercase">
        Incident sources
      </h3>
      {sources.isPending && <p className="text-xs text-zinc-500">Loading…</p>}
      {sources.isError && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {sources.error.message}
        </p>
      )}
      {sources.data?.map((s) => (
        <SourceCard key={s.system} source={s} />
      ))}
    </section>
  )
}

function SourceCard({ source }: { source: IncidentSource }) {
  const connect = useConnectIncidentSource()
  const [clientId, setClientId] = useState('')
  const [secret, setSecret] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [changingKey, setChangingKey] = useState(false)
  const state = status(source)
  const hasClient = Boolean(source.server?.oauth_client_id)
  const askClient = source.needs_client && (!hasClient || !state)
  const keyed = source.auth === 'api_key'
  const askKey = keyed && (!state || changingKey)
  const canConnect =
    (!source.needs_client || hasClient || (clientId.trim() && secret.trim())) &&
    (!keyed || apiKey.trim() !== '')
  const send = () =>
    connect.mutate(
      {
        system: source.system,
        client_id: clientId.trim() || undefined,
        client_secret: secret.trim() || undefined,
        api_key: apiKey.trim() || undefined,
      },
      {
        onSuccess: () => {
          setApiKey('')
          setChangingKey(false)
        },
      },
    )

  return (
    <section
      aria-label={source.label}
      className="space-y-1.5 rounded-lg border border-zinc-200 px-4 py-3 dark:border-zinc-800"
    >
      <div className="flex items-center gap-3">
        <Siren className="size-4 text-zinc-500" aria-hidden />
        <p className="flex-1 font-medium">
          {source.label}
          <span className="font-normal text-zinc-500">
            {' '}
            · {source.url.replace(/^https:\/\//, '')}
          </span>
        </p>
        {!state && (
          <Button
            variant="primary"
            className="h-7"
            disabled={!canConnect || connect.isPending}
            onClick={send}
          >
            {connect.isPending ? 'Connecting…' : `Connect ${source.label}`}
          </Button>
        )}
        {state && keyed && !changingKey && (
          <Button className="h-7" onClick={() => setChangingKey(true)}>
            Change key
          </Button>
        )}
      </div>
      {state && (
        <p className="text-xs">
          <StatusDot tone={state.tone} label={state.label} />
        </p>
      )}
      <p className="text-xs text-zinc-500">{source.note}</p>
      {askKey && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-0.5 text-xs">
            <span>API key</span>
            <input
              type="password"
              value={apiKey}
              autoComplete="off"
              onChange={(e) => setApiKey(e.target.value)}
              className={cn(FIELD, 'w-72')}
            />
          </label>
          {state && (
            <>
              <Button
                variant="primary"
                className="h-7"
                disabled={!apiKey.trim() || connect.isPending}
                onClick={send}
              >
                Save key
              </Button>
              <Button className="h-7" onClick={() => setChangingKey(false)}>
                Cancel
              </Button>
            </>
          )}
        </div>
      )}
      {askClient && (
        <div className="flex flex-wrap gap-2">
          <label className="flex flex-col gap-0.5 text-xs">
            <span>Client ID</span>
            <input
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              className={FIELD}
            />
          </label>
          <label className="flex flex-col gap-0.5 text-xs">
            <span>Client secret</span>
            <input
              type="password"
              value={secret}
              autoComplete="off"
              onChange={(e) => setSecret(e.target.value)}
              className={FIELD}
            />
          </label>
          <p className="basis-full text-xs text-zinc-500">The secret is kept in your Keychain.</p>
        </div>
      )}
      {source.redirect_uri && (
        <p className="text-xs text-zinc-500">
          Redirect URL for your Slack app:{' '}
          <span className="font-mono text-zinc-700 select-all dark:text-zinc-300">
            {source.redirect_uri}
          </span>
        </p>
      )}
      {source.tools.length > 0 && (
        <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-zinc-500">
          <span>Reads with:</span>
          {source.tools.map((t) => (
            <span
              key={t.name}
              className="inline-flex items-center gap-0.5 font-mono"
              title={t.available || !state ? undefined : 'The server doesn’t list this tool'}
            >
              {t.available && <Check className="size-3 text-green-600" aria-label="listed" />}
              {t.name}
            </span>
          ))}
        </p>
      )}
      {connect.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {connect.error.message}
        </p>
      )}
    </section>
  )
}
