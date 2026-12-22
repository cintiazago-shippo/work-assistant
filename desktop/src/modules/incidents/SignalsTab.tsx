import { ExternalLink, Pencil, RotateCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import {
  type Investigation,
  type MySignalKind,
  type Signal,
  type Source,
  useAddSignal,
  useAddSource,
  useCollect,
  useEditSignal,
  useInvestigate,
  useRepos,
  useRuns,
  useRemoveSignal,
  useSignals,
} from './api'
import { SYSTEM_LABEL } from './format'
import { FIELD } from './IncidentsPage'

const STATE: Record<Source['state'], { label: string; tone: string }> = {
  pending: {
    label: 'Waiting',
    tone: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
  },
  collecting: {
    label: 'Collecting…',
    tone: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300',
  },
  collected: {
    label: 'Collected',
    tone: 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
  },
  failed: { label: 'Failed', tone: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300' },
  not_connected: {
    label: 'Not connected',
    tone: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
  },
}

const MINE: { kind: MySignalKind; label: string }[] = [
  { kind: 'note', label: 'Note' },
  { kind: 'stack_trace', label: 'Stack trace' },
  { kind: 'log_query', label: 'Log query' },
  { kind: 'metric', label: 'Metric' },
  { kind: 'slack_thread', label: 'Slack thread' },
  { kind: 'link', label: 'Link' },
]

const time = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** Signals (INC-FR-02, 11; design S6.0): what the app read from the sources, and mine. */
export function SignalsTab({
  item,
  onInvestigate,
}: {
  item: Investigation
  onInvestigate?: () => void
}) {
  const query = useSignals(item.id)
  const collect = useCollect(item.id)
  const addSource = useAddSource(item.id)
  const [link, setLink] = useState('')
  const [adding, setAdding] = useState(false)
  const data = query.data
  const deploys = deployTimes(data?.items ?? [])

  return (
    <div className="grid max-w-5xl gap-5 text-[13px] lg:grid-cols-[1fr_300px]">
      <section aria-label="Signals" className="flex min-w-0 flex-col gap-3">
        <div className="flex flex-wrap gap-2">
          <form
            className="flex min-w-60 flex-1"
            onSubmit={(e) => {
              e.preventDefault()
              if (link.trim()) addSource.mutate(link.trim(), { onSuccess: () => setLink('') })
            }}
          >
            <label className="flex flex-1">
              <span className="sr-only">Add a source link</span>
              <input
                value={link}
                onChange={(e) => setLink(e.target.value)}
                placeholder="Add a New Relic, Jira, Slack or incident.io link…"
                className={cn(FIELD, 'flex-1')}
              />
            </label>
          </form>
          <Button variant="secondary" onClick={() => setAdding(true)}>
            Add signal…
          </Button>
          <Button
            variant="secondary"
            disabled={!item.sources.length || collect.isPending}
            onClick={() => collect.mutate(null)}
          >
            Collect again
          </Button>
        </div>
        {[addSource, collect].map(
          (m, i) =>
            m.isError && (
              <p key={i} role="alert" className="text-red-700 dark:text-red-400">
                {message(m.error)}
              </p>
            ),
        )}
        {query.isPending && <p className="text-zinc-500">Loading…</p>}
        {query.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            The signals couldn't be loaded: {message(query.error)}
          </p>
        )}
        {data && data.items.length === 0 && (
          <p className="rounded-lg border border-dashed border-zinc-300 px-4 py-8 text-center text-zinc-500 dark:border-zinc-700">
            {item.sources.length
              ? 'No signals yet. Sources being read show in the panel; add your own with Add signal….'
              : 'Add a link to a source, or your own signal with Add signal….'}
          </p>
        )}
        <ul className="flex flex-col gap-3">
          {data?.items.map((s) => (
            <SignalCard key={s.id} signal={s} investigationId={item.id} deploys={deploys} />
          ))}
        </ul>
      </section>
      <div className="flex h-fit flex-col gap-4">
        <SourcesPanel sources={data?.sources ?? item.sources} onCollect={collect.mutate} />
        <InvestigateWith item={item} onStarted={onInvestigate} />
      </div>
      {adding && <SignalDialog investigationId={item.id} onClose={() => setAdding(false)} />}
    </div>
  )
}

function SourcesPanel({
  sources,
  onCollect,
}: {
  sources: Source[]
  onCollect: (ref: string) => void
}) {
  return (
    <aside
      aria-label="Sources"
      className="flex h-fit flex-col gap-3 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
    >
      <h3 className="text-xs font-semibold tracking-wide text-zinc-500 uppercase">Sources</h3>
      {sources.length === 0 && <p className="text-zinc-500">No sources yet.</p>}
      <ul className="flex flex-col gap-2.5">
        {sources.map((s) => {
          const ref = `${s.system}:${s.key}`
          const state = STATE[s.state]
          return (
            <li
              key={ref}
              aria-label={`${SYSTEM_LABEL[s.system]} ${s.key}`}
              className="flex flex-col"
            >
              <div className="flex items-center gap-2">
                <span className="min-w-0 flex-1 truncate font-medium">
                  {SYSTEM_LABEL[s.system]} · {s.key}
                </span>
                <span
                  className={cn('rounded-full px-2 py-0.5 text-[11px] font-semibold', state.tone)}
                >
                  {state.label}
                </span>
              </div>
              <span className="text-xs text-zinc-500">
                {s.reason ??
                  (s.state === 'collected' && s.collected_at
                    ? `Read at ${time(s.collected_at)}`
                    : '')}
              </span>
              {s.state === 'not_connected' && (
                <Link
                  to="/settings"
                  className="mt-0.5 w-fit text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                >
                  Open Settings → Integrations
                </Link>
              )}
              {(s.state === 'failed' || s.state === 'collected') && (
                <button
                  type="button"
                  onClick={() => onCollect(ref)}
                  className="mt-0.5 inline-flex w-fit items-center gap-1 text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                >
                  <RotateCw className="size-3" aria-hidden />
                  Read again
                  <span className="sr-only"> {s.key}</span>
                </button>
              )}
            </li>
          )
        })}
      </ul>
      <p className="border-t border-zinc-200 pt-3 text-xs text-zinc-500 dark:border-zinc-800">
        Read with read-only tools only. Signals stay on this Mac.
      </p>
    </aside>
  )
}

function SignalCard({
  signal,
  investigationId,
  deploys,
}: {
  signal: Signal
  investigationId: string
  deploys: number[]
}) {
  const remove = useRemoveSignal(investigationId)
  const [editing, setEditing] = useState(false)
  const system = signal.source ? signal.source.split(':')[0] : null
  const badge = system && system in SYSTEM_LABEL ? SYSTEM_LABEL[system as Source['system']] : 'You'
  const data = signal.data as Record<string, unknown>
  return (
    <li
      aria-label={signal.title}
      className="flex flex-col gap-2 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
    >
      <div className="flex items-start gap-2">
        <span
          className={cn(
            'rounded px-1.5 py-0.5 text-[11px] font-semibold',
            signal.added_by === 'me'
              ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
              : 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300',
          )}
        >
          {badge}
        </span>
        <h4 className="min-w-0 flex-1 font-semibold">{signal.title}</h4>
        <span className="text-xs whitespace-nowrap text-zinc-500">{time(signal.created_at)}</span>
        {signal.added_by === 'me' && (
          <button
            type="button"
            aria-label={`Edit ${signal.title}`}
            onClick={() => setEditing(true)}
            className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800"
          >
            <Pencil className="size-3.5" aria-hidden />
          </button>
        )}
        {signal.added_by === 'me' && (
          <button
            type="button"
            aria-label={`Remove ${signal.title}`}
            onClick={() => remove.mutate(signal.id)}
            className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800"
          >
            <Trash2 className="size-3.5" aria-hidden />
          </button>
        )}
      </div>
      {signal.kind === 'error_rate' && Array.isArray(data.points) && (
        <Chart
          points={data.points as [number, number][]}
          unit={String(data.unit ?? '')}
          deploys={deploys}
        />
      )}
      {signal.kind === 'errors' && typeof data.stack === 'string' && data.stack ? (
        <>
          <Groups groups={data.groups} />
          <pre className="overflow-x-auto rounded-md bg-zinc-50 p-3 font-mono text-xs dark:bg-zinc-900">
            {data.stack}
          </pre>
        </>
      ) : (
        signal.body_md && (
          <p
            className={cn(
              'whitespace-pre-wrap text-zinc-700 dark:text-zinc-300',
              (signal.kind === 'stack_trace' || signal.kind === 'log_query') &&
                'rounded-md bg-zinc-50 p-3 font-mono text-xs dark:bg-zinc-900',
            )}
          >
            {signal.body_md}
          </p>
        )
      )}
      {signal.url && (
        <a
          href={signal.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex w-fit items-center gap-1 text-xs text-indigo-600 hover:underline dark:text-indigo-400"
        >
          Open
          <ExternalLink className="size-3" aria-hidden />
        </a>
      )}
      {editing && (
        <SignalDialog
          investigationId={investigationId}
          signal={signal}
          onClose={() => setEditing(false)}
        />
      )}
    </li>
  )
}

function Groups({ groups }: { groups: unknown }) {
  if (!Array.isArray(groups) || groups.length < 2) return null
  return (
    <ul className="text-xs text-zinc-600 dark:text-zinc-400">
      {(groups as { name: string; count: number | null }[]).slice(1).map((g) => (
        <li key={g.name}>
          {g.name}
          {g.count ? ` · ${g.count}` : ''}
        </li>
      ))}
    </ul>
  )
}

/** Deployment times (seconds) from the deployments signals, to mark on the chart. */
function deployTimes(items: Signal[]): number[] {
  return items
    .filter((s) => s.kind === 'deployments')
    .flatMap((s) => (s.data as { events?: { at: string | null }[] }).events ?? [])
    .map((e) => (e.at ? Date.parse(e.at) / 1000 : NaN))
    .filter((t) => !Number.isNaN(t))
}

const W = 600
const H = 80

export function Chart({
  points,
  unit,
  deploys,
}: {
  points: [number, number][]
  unit: string
  deploys: number[]
}) {
  if (points.length < 2) return null
  const xs = points.map((p) => p[0])
  const ys = points.map((p) => p[1])
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
  const top = Math.max(...ys) || 1
  const x = (t: number) => ((t - x0) / (x1 - x0 || 1)) * W
  const y = (v: number) => H - 4 - (v / top) * (H - 12)
  const line = points.map((p) => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ')
  const inside = deploys.filter((t) => t >= x0 && t <= x1)
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={`Chart: ${Math.min(...ys).toFixed(2)}${unit} to ${top.toFixed(2)}${unit}${
        inside.length ? `, ${inside.length} deployment${inside.length > 1 ? 's' : ''} marked` : ''
      }`}
      className="h-20 w-full text-indigo-600 dark:text-indigo-400"
    >
      {inside.map((t) => (
        <line
          key={t}
          x1={x(t)}
          x2={x(t)}
          y1={0}
          y2={H}
          strokeDasharray="3 3"
          className="stroke-zinc-400"
          vectorEffect="non-scaling-stroke"
        />
      ))}
      <polyline
        points={line}
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  )
}

/** Add one of my signals, or edit one (its kind stays). */
function SignalDialog({
  investigationId,
  signal,
  onClose,
}: {
  investigationId: string
  signal?: Signal
  onClose: () => void
}) {
  const add = useAddSignal(investigationId)
  const edit = useEditSignal(investigationId)
  const save = signal ? edit : add
  const [kind, setKind] = useState<MySignalKind>('note')
  const [title, setTitle] = useState(signal?.title ?? '')
  const [body, setBody] = useState(signal?.body_md ?? '')
  const [url, setUrl] = useState(signal?.url ?? '')
  const ready = title.trim() && (body.trim() || url.trim())
  return (
    <Dialog title={signal ? 'Edit signal' : 'Add signal'} onClose={onClose} className="w-[480px]">
      <form
        className="flex flex-col gap-3 text-[13px]"
        onSubmit={(e) => {
          e.preventDefault()
          if (!ready) return
          const fields = { title: title.trim(), body_md: body, url: url.trim() || null }
          if (signal) edit.mutate({ signalId: signal.id, ...fields }, { onSuccess: onClose })
          else add.mutate({ kind, ...fields }, { onSuccess: onClose })
        }}
      >
        <label className="flex flex-col gap-1">
          <span className="font-medium">Kind</span>
          <select
            value={signal?.kind ?? kind}
            disabled={Boolean(signal)}
            onChange={(e) => setKind(e.target.value as MySignalKind)}
            className={FIELD}
          >
            {MINE.map((m) => (
              <option key={m.kind} value={m.kind}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Title</span>
          <input
            data-autofocus
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
            className={FIELD}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Details</span>
          <textarea
            rows={5}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            className="resize-y rounded-md border border-zinc-300 bg-transparent px-2.5 py-2 font-mono text-xs outline-none focus:border-indigo-500 dark:border-zinc-700"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Link</span>
          <input
            value={url}
            type="url"
            placeholder="https://…"
            onChange={(e) => setUrl(e.target.value)}
            className={FIELD}
          />
        </label>
        {save.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {message(save.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!ready || save.isPending}>
            {signal ? 'Save' : 'Add signal'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

const NO_REPO = ''

/** *Investigate with* (INC-FR-03, design S6.0): the clone the signals point at (or one I
 * pick, or none), then the read-only investigator. */
export function InvestigateWith({
  item,
  onStarted,
}: {
  item: Investigation
  onStarted?: () => void
}) {
  const repos = useRepos(item.id)
  const runs = useRuns(item.id)
  const investigate = useInvestigate(item.id)
  const [picked, setPicked] = useState<string | null>(null)
  const mine = runs.data?.items.filter((r) => r.profile === 'investigator') ?? []
  const running = mine.some((r) => r.status === 'running')
  const ran = mine.length > 0
  const repo = picked ?? repos.data?.suggested ?? NO_REPO
  const commit = repos.data?.commit
  return (
    <section
      aria-label="Investigate"
      className="flex flex-col gap-2.5 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
    >
      <h3 className="text-xs font-semibold tracking-wide text-zinc-500 uppercase">
        Investigate with
      </h3>
      <label className="flex flex-col gap-1">
        <span className="sr-only">Repository</span>
        <select
          value={repo}
          onChange={(e) => setPicked(e.target.value)}
          className={FIELD}
          disabled={repos.isPending}
        >
          <option value={NO_REPO}>No repo: signals and tools only</option>
          {repos.data?.clones.map((c) => (
            <option key={c.path} value={c.path}>
              {c.name}
              {c.path === repos.data?.suggested ? ' (suggested)' : ''}
            </option>
          ))}
        </select>
      </label>
      <p className="text-xs text-zinc-500">
        {repo
          ? commit
            ? `At the deployed commit ${commit.slice(0, 7)}, read-only.`
            : 'At its default branch, read-only.'
          : 'The investigator won’t read code.'}
      </p>
      <Button
        variant="primary"
        disabled={running || investigate.isPending}
        onClick={() => investigate.mutate(repo || null, { onSuccess: () => onStarted?.() })}
      >
        {running ? 'Investigating…' : ran ? 'Run again' : 'Investigate'}
      </Button>
      <p className="text-xs text-zinc-500">
        Opus, up to $3 · sends the signals to Claude · read-only tools only.
      </p>
      {investigate.isError && (
        <p role="alert" className="text-xs text-red-700 dark:text-red-400">
          {message(investigate.error)}
        </p>
      )}
    </section>
  )
}
