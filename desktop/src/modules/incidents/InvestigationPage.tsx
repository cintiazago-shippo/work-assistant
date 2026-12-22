import { ArrowLeft, ExternalLink, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Tabs } from '@/shared/ui/Tabs'

import {
  type Investigation,
  type InvestigationEdit,
  type Kind,
  type Severity,
  type Status,
  useAddSource,
  useEditInvestigation,
  useInvestigation,
  useHypotheses,
  useRemoveSource,
  useRuns,
  useSignals,
} from './api'
import { AgentsTab } from './AgentsTab'
import { HypothesesTab } from './HypothesesTab'
import { TimelineTab } from './TimelineTab'
import { KIND_LABEL, SEVERITIES, SeverityChip, STATUS_LABEL, SYSTEM_LABEL } from './format'
import { FIELD } from './IncidentsPage'
import { SignalsTab } from './SignalsTab'

type TabId = 'overview' | 'signals' | 'hypotheses' | 'timeline' | 'agents'
/** The status menu offers these; resolving comes with its root cause (S6.4). */
const MOVES: Status[] = ['open', 'investigating', 'mitigated']

/** An investigation (F2, design S6.0): header and tabs; Overview (S6.1), Signals (S6.2),
 * Hypotheses, Timeline and Agents (S6.3). */
export function InvestigationPage() {
  const { investigationId = '' } = useParams()
  const query = useInvestigation(investigationId)
  if (query.isPending) return <p className="p-6 text-zinc-500">Loading…</p>
  if (query.isError || !query.data) {
    return (
      <div className="mx-auto max-w-xl space-y-3 py-10 text-center">
        <p>This investigation couldn't be loaded.</p>
        <Link to="/incidents" className="text-indigo-600 hover:underline dark:text-indigo-400">
          Back to Incidents
        </Link>
      </div>
    )
  }
  return <Detail item={query.data} />
}

function Detail({ item }: { item: Investigation }) {
  const [tab, setTab] = useState<TabId>('overview')
  const edit = useEditInvestigation(item)
  const save = (body: InvestigationEdit) => edit.mutate(body)
  const signals = useSignals(item.id)
  const hypotheses = useHypotheses(item.id)
  const runs = useRuns(item.id)
  const runItems = runs.data?.items ?? []
  const spent = runItems.reduce((sum, r) => sum + (r.cost_usd ?? 0), 0)
  // A run that ends brings hypotheses, timeline entries and signals: refresh them.
  const ended = runItems.filter((r) => r.status !== 'running').length
  const client = useQueryClient()
  useEffect(() => {
    if (ended > 0) void client.invalidateQueries({ queryKey: ['incidents'] })
  }, [ended, client])

  return (
    <div className="flex flex-col">
      <header className="flex flex-col gap-2 px-6 pt-4">
        <div className="flex flex-wrap items-center gap-3">
          <Link
            to="/incidents"
            aria-label="Back to Incidents"
            className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <ArrowLeft className="size-4" aria-hidden />
          </Link>
          <SeverityChip severity={item.severity} />
          <h2 className="min-w-0 truncate text-lg font-semibold">{item.title}</h2>
          <label className="flex items-center">
            <span className="sr-only">Status</span>
            <select
              value={item.status}
              onChange={(e) => save({ status: e.target.value as Status })}
              className={cn(FIELD, 'h-7 rounded-full text-xs font-semibold')}
            >
              {(MOVES.includes(item.status) ? MOVES : [item.status, 'investigating' as Status]).map(
                (s) => (
                  <option key={s} value={s}>
                    {s === 'investigating' && !MOVES.includes(item.status)
                      ? 'Reopen (investigating)'
                      : STATUS_LABEL[s]}
                  </option>
                ),
              )}
            </select>
          </label>
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-zinc-500">
          <span>
            #{item.number} · {KIND_LABEL[item.kind]} · opened{' '}
            {new Date(item.opened_at).toLocaleString([], {
              month: 'short',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            })}
          </span>
          {item.sources
            .filter((s) => s.url)
            .map((s) => (
              <a
                key={`${s.system}:${s.key}`}
                href={s.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-indigo-600 hover:underline dark:text-indigo-400"
              >
                {SYSTEM_LABEL[s.system]} {s.key}
                <ExternalLink className="size-3" aria-hidden />
              </a>
            ))}
          {runItems.length > 0 && (
            <span>
              {runItems.length} investigator run{runItems.length === 1 ? '' : 's'} · $
              {spent.toFixed(2)}
            </span>
          )}
        </div>
        {edit.isError && (
          <p role="alert" className="text-[13px] text-red-700 dark:text-red-400">
            {edit.error instanceof Error ? edit.error.message : String(edit.error)}
          </p>
        )}
      </header>
      <div className="px-6 pt-2 pb-5">
        <Tabs
          label="Investigation"
          value={tab}
          onChange={setTab}
          tabs={[
            { id: 'overview', label: 'Overview' },
            { id: 'signals', label: 'Signals', badge: signals.data?.items.length || undefined },
            {
              id: 'hypotheses',
              label: 'Hypotheses',
              badge: hypotheses.data?.items.length || undefined,
            },
            { id: 'timeline', label: 'Timeline' },
            { id: 'agents', label: 'Agents', badge: runItems.length || undefined },
          ]}
        >
          {tab === 'overview' ? (
            <Overview key={item.id} item={item} save={save} />
          ) : tab === 'signals' ? (
            <SignalsTab item={item} onInvestigate={() => setTab('agents')} />
          ) : tab === 'hypotheses' ? (
            <HypothesesTab item={item} save={save} />
          ) : tab === 'timeline' ? (
            <TimelineTab item={item} />
          ) : (
            <AgentsTab item={item} />
          )}
        </Tabs>
      </div>
    </div>
  )
}

function Overview({ item, save }: { item: Investigation; save: (b: InvestigationEdit) => void }) {
  const [title, setTitle] = useState(item.title)
  const [notes, setNotes] = useState(item.notes_md)
  const [link, setLink] = useState('')
  const add = useAddSource(item.id)
  const remove = useRemoveSource(item.id)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const onNotes = (value: string) => {
    setNotes(value)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => save({ notes_md: value }), 600)
  }

  return (
    <div className="grid max-w-4xl gap-6 text-[13px] md:grid-cols-[2fr_1fr]">
      <section aria-label="Details" className="flex flex-col gap-3">
        <label className="flex flex-col gap-1">
          <span className="font-medium">Title</span>
          <input
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
            onBlur={() => title.trim() && title.trim() !== item.title && save({ title })}
            className={FIELD}
          />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className="flex flex-col gap-1">
            <span className="font-medium">Kind</span>
            <select
              value={item.kind}
              onChange={(e) => save({ kind: e.target.value as Kind })}
              className={FIELD}
            >
              <option value="incident">Incident</option>
              <option value="bug">Bug</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="font-medium">Severity</span>
            <select
              value={item.severity}
              onChange={(e) => save({ severity: e.target.value as Severity })}
              className={FIELD}
            >
              {SEVERITIES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        </div>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Notes</span>
          <textarea
            rows={8}
            value={notes}
            onChange={(e) => onNotes(e.target.value)}
            placeholder="What you know so far…"
            className="resize-y rounded-md border border-zinc-300 bg-transparent px-2.5 py-2 outline-none focus:border-indigo-500 dark:border-zinc-700"
          />
        </label>
      </section>
      <section aria-label="Sources" className="flex flex-col gap-2">
        <h3 className="font-semibold">Sources</h3>
        {item.sources.length === 0 && <p className="text-zinc-500">No sources yet.</p>}
        <ul className="flex flex-col gap-1.5">
          {item.sources.map((s, i) => (
            <li
              key={`${s.system}:${s.key}`}
              className="flex items-center gap-2 rounded-md border border-zinc-200 px-2 py-1.5 dark:border-zinc-800"
            >
              <span className="text-xs font-semibold text-zinc-500">{SYSTEM_LABEL[s.system]}</span>
              <span className="min-w-0 flex-1 truncate">{s.label}</span>
              <button
                type="button"
                aria-label={`Remove ${s.label}`}
                onClick={() => remove.mutate(i)}
                className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800"
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (link.trim()) add.mutate(link.trim(), { onSuccess: () => setLink('') })
          }}
        >
          <label className="flex flex-1">
            <span className="sr-only">Add a link</span>
            <input
              value={link}
              onChange={(e) => setLink(e.target.value)}
              placeholder="Add a Jira, New Relic, incident.io or Slack link…"
              className={cn(FIELD, 'flex-1')}
            />
          </label>
          <Button type="submit" disabled={!link.trim() || add.isPending}>
            Add
          </Button>
        </form>
        {add.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {add.error instanceof Error ? add.error.message : String(add.error)}
          </p>
        )}
      </section>
    </div>
  )
}
