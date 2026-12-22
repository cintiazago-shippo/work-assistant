import { Plus, Siren } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, Route, Routes, useNavigate } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'
import { EmptyState } from '@/shared/ui/EmptyState'

import {
  type Filters,
  type Investigation,
  type Kind,
  type ParsedSource,
  type Severity,
  type SourcePreview,
  type StatusFilter,
  useInvestigations,
  useOpenInvestigation,
  useParseSource,
  usePreviewSource,
} from './api'
import { KIND_LABEL, SEVERITIES, SeverityChip, StatusPill, SYSTEM_LABEL } from './format'
import { InvestigationPage } from './InvestigationPage'

export function IncidentsPage() {
  return (
    <Routes>
      <Route index element={<ListPage />} />
      <Route path=":investigationId" element={<InvestigationPage />} />
    </Routes>
  )
}

export const FIELD =
  'h-8 rounded-md border border-zinc-300 bg-transparent px-2.5 text-[13px] outline-none focus:border-indigo-500 dark:border-zinc-700 dark:bg-zinc-950'

/** Kept for the session (S6.1). */
const NO_FILTERS: Filters = { kind: null, severity: null, status: 'not_closed' }
let lastFilters: Filters = NO_FILTERS
/** For tests: back to the default filters. */
export function resetIncidentFilters() {
  lastFilters = NO_FILTERS
}

function ListPage() {
  const [filters, setFilters] = useState<Filters>(lastFilters)
  const [creating, setCreating] = useState(false)
  const list = useInvestigations(filters)
  useEffect(() => {
    lastFilters = filters
  }, [filters])

  // ⌘N on this page: New investigation
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'n') {
        e.preventDefault()
        setCreating(true)
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const items = list.data?.items ?? []
  const filtered =
    filters.kind !== null || filters.severity !== null || filters.status !== 'not_closed'
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 py-6">
      <div className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Filters" className="flex flex-1 flex-wrap gap-3">
          <Select
            label="Kind"
            value={filters.kind ?? ''}
            options={[
              ['', 'All'],
              ['incident', 'Incidents'],
              ['bug', 'Bugs'],
            ]}
            onChange={(v) => setFilters({ ...filters, kind: (v || null) as Kind | null })}
          />
          <Select
            label="Severity"
            value={filters.severity ?? ''}
            options={[['', 'All'], ...SEVERITIES.map((s) => [s, s] as [string, string])]}
            onChange={(v) => setFilters({ ...filters, severity: (v || null) as Severity | null })}
          />
          <Select
            label="Status"
            value={filters.status}
            options={[
              ['not_closed', 'Not closed'],
              ['all', 'All'],
              ['open', 'Open'],
              ['investigating', 'Investigating'],
              ['mitigated', 'Mitigated'],
              ['resolved', 'Resolved'],
              ['closed', 'Closed'],
            ]}
            onChange={(v) => setFilters({ ...filters, status: v as StatusFilter })}
          />
        </div>
        <Button variant="primary" onClick={() => setCreating(true)}>
          <Plus className="size-4" aria-hidden />
          New investigation
          <kbd className="ml-1 font-sans text-[11px] opacity-75">⌘N</kbd>
        </Button>
      </div>

      {list.isPending && <p className="text-zinc-500">Loading investigations…</p>}
      {list.isError && (
        <p role="alert" className="text-red-700 dark:text-red-400">
          Couldn't load investigations: {String(list.error)}
        </p>
      )}
      {list.isSuccess && items.length === 0 && !filtered && (
        <EmptyState
          icon={Siren}
          title="No investigations yet"
          action={
            <Button variant="primary" onClick={() => setCreating(true)}>
              New investigation
            </Button>
          }
        >
          Paste a Jira key, a New Relic link, an incident.io incident or a Slack thread to start
          one.
        </EmptyState>
      )}
      {list.isSuccess && items.length === 0 && filtered && (
        <p className="text-zinc-500">No investigations match these filters.</p>
      )}
      {items.length > 0 && <Table items={items} />}
      {creating && <NewInvestigation onClose={() => setCreating(false)} />}
    </div>
  )
}

function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: string
  options: [string, string][]
  onChange: (v: string) => void
}) {
  return (
    <label className="flex items-center gap-1.5 text-[13px] text-zinc-600 dark:text-zinc-400">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={cn(FIELD, 'text-zinc-900 dark:text-zinc-100')}
      >
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  )
}

function Table({ items }: { items: Investigation[] }) {
  return (
    <table aria-label="Investigations" className="w-full border-collapse text-[13px]">
      <thead>
        <tr className="text-left text-xs text-zinc-500">
          <th className="border-b border-zinc-200 p-2 font-medium dark:border-zinc-800">
            Severity
          </th>
          <th className="border-b border-zinc-200 p-2 font-medium dark:border-zinc-800">
            Investigation
          </th>
          <th className="border-b border-zinc-200 p-2 font-medium dark:border-zinc-800">Status</th>
          <th className="border-b border-zinc-200 p-2 font-medium dark:border-zinc-800">
            Root cause
          </th>
          <th className="border-b border-zinc-200 p-2 font-medium dark:border-zinc-800">
            Fix task
          </th>
          <th className="border-b border-zinc-200 p-2 font-medium dark:border-zinc-800">Updated</th>
        </tr>
      </thead>
      <tbody>
        {items.map((x) => (
          <tr key={x.id} aria-label={x.title} className="hover:bg-zinc-50 dark:hover:bg-zinc-900">
            <td className="border-b border-zinc-100 p-2 dark:border-zinc-900">
              <SeverityChip severity={x.severity} />
            </td>
            <td className="border-b border-zinc-100 p-2 dark:border-zinc-900">
              <Link to={`/incidents/${x.id}`} className="font-medium hover:underline">
                {x.title}
              </Link>
              <div className="text-xs text-zinc-500">
                #{x.number} · {KIND_LABEL[x.kind]}
                {x.sources.map((s) => ` · ${SYSTEM_LABEL[s.system]} ${s.key}`).join('')}
              </div>
            </td>
            <td className="border-b border-zinc-100 p-2 dark:border-zinc-900">
              <StatusPill status={x.status} />
            </td>
            <td className="border-b border-zinc-100 p-2 text-zinc-700 dark:border-zinc-900 dark:text-zinc-300">
              {x.root_cause ?? '—'}
            </td>
            <td className="border-b border-zinc-100 p-2 dark:border-zinc-900">
              {x.fix_task_id ? (
                <Link
                  to={`/tasks/${x.fix_task_id}`}
                  className="text-indigo-600 hover:underline dark:text-indigo-400"
                >
                  {x.fix_task_done ? '✓ ' : ''}
                  {x.fix_task_title}
                </Link>
              ) : (
                <span className="text-zinc-400">—</span>
              )}
            </td>
            <td className="border-b border-zinc-100 p-2 text-zinc-500 dark:border-zinc-900">
              {updated(x.updated_at)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function updated(at: string): string {
  const d = new Date(at)
  const today = new Date()
  if (d.toDateString() === today.toDateString()) {
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' })
}

/** New investigation (design S6.0): a link or key, or blank. */
function NewInvestigation({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const open = useOpenInvestigation()
  const parse = useParseSource()
  const preview = usePreviewSource()
  const [link, setLink] = useState('')
  const [title, setTitle] = useState<string | null>(null) // null: not typed yet
  const [kind, setKind] = useState<Kind | ''>('')
  const [severity, setSeverity] = useState<Severity | ''>('')
  const [recognised, setRecognised] = useState<ParsedSource | null>(null)
  const [found, setFound] = useState<SourcePreview | null>(null)
  const [linkError, setLinkError] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const asked = useRef('')

  useEffect(() => () => window.clearTimeout(timer.current), [])
  const onLink = (value: string) => {
    setLink(value)
    setRecognised(null)
    setFound(null)
    setLinkError(null)
    window.clearTimeout(timer.current)
    const typed = value.trim()
    asked.current = typed
    if (!typed) return
    timer.current = window.setTimeout(() => {
      parse.mutate(typed, {
        onSuccess: (p) => {
          setRecognised(p)
          // The source's own title and severity, read with read-only tools (≤ 5 s).
          preview.mutate(typed, {
            onSuccess: (f) => asked.current === typed && setFound(f),
          })
        },
        onError: (e) => setLinkError(e instanceof Error ? e.message : String(e)),
      })
    }, 250)
  }
  const shownKind: Kind = kind || recognised?.kind || 'bug'
  const shownSeverity: Severity = severity || found?.severity || 'SEV3'
  const shownTitle = title ?? found?.title ?? ''
  const ready = !linkError && (link.trim() ? recognised !== null : shownTitle.trim() !== '')
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!ready) return
    open.mutate(
      {
        source: link.trim() || null,
        title: shownTitle.trim() || null,
        kind: shownKind,
        severity: shownSeverity,
      },
      { onSuccess: (x) => void navigate(`/incidents/${x.id}`) },
    )
  }

  return (
    <Dialog title="New investigation" onClose={onClose} className="max-w-xl">
      <form onSubmit={submit} className="flex flex-col gap-3 text-[13px]">
        <p className="text-zinc-600 dark:text-zinc-400">
          Paste a Jira key, a New Relic link, an incident.io incident or a Slack thread — or leave
          it empty.
        </p>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Link or key</span>
          <input
            data-autofocus
            value={link}
            onChange={(e) => onLink(e.target.value)}
            className={FIELD}
          />
        </label>
        {recognised && (
          <p className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-xs font-semibold text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300">
              {SYSTEM_LABEL[recognised.source.system]}
            </span>
            <span className="text-zinc-700 dark:text-zinc-300">{recognised.source.label}</span>
            {preview.isPending && <span className="text-zinc-500">Reading it…</span>}
            {found?.reason && <span className="text-zinc-500">· {found.reason}</span>}
          </p>
        )}
        {linkError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {linkError}
          </p>
        )}
        <div className="flex flex-wrap gap-3">
          <label className="flex min-w-60 flex-[2] flex-col gap-1">
            <span className="font-medium">Title</span>
            <input
              value={shownTitle}
              maxLength={200}
              placeholder={recognised ? `${recognised.source.label} (or the source's title)` : ''}
              onChange={(e) => setTitle(e.target.value)}
              className={FIELD}
            />
          </label>
          <label className="flex flex-1 flex-col gap-1">
            <span className="font-medium">Kind</span>
            <select
              value={shownKind}
              onChange={(e) => setKind(e.target.value as Kind)}
              className={FIELD}
            >
              <option value="incident">Incident</option>
              <option value="bug">Bug</option>
            </select>
          </label>
          <label className="flex flex-1 flex-col gap-1">
            <span className="font-medium">Severity</span>
            <select
              value={shownSeverity}
              onChange={(e) => setSeverity(e.target.value as Severity)}
              className={FIELD}
            >
              {SEVERITIES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        </div>
        {open.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {open.error instanceof Error ? open.error.message : String(open.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!ready || open.isPending}>
            Open investigation
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
