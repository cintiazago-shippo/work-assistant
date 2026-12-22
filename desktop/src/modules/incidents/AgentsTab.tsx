import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { cn } from '@/shared/ui/cn'
import { DetailsPanel } from '@/shared/ui/DetailsPanel'

import { type Investigation, type InvestigatorRun, useHypotheses, useRunLog, useRuns } from './api'
import { ReproDetails, VerdictChip } from './Reproduce'

const STATUS: Record<InvestigatorRun['status'], { label: string; tone: string }> = {
  running: {
    label: 'Running',
    tone: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
  },
  finished: {
    label: 'Finished',
    tone: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300',
  },
  failed: { label: 'Failed', tone: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300' },
  stopped: {
    label: 'Stopped',
    tone: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
  },
}

const time = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })

function minutes(run: InvestigatorRun): string | null {
  if (!run.finished_at) return null
  const m = Math.max(
    1,
    Math.round((Date.parse(run.finished_at) - Date.parse(run.started_at)) / 60000),
  )
  return `${m} min`
}

/** What the run read: the clone and its commit, or the signals only. */
export function readLine(run: InvestigatorRun): string {
  if (!run.repo) return 'signals and read-only tools only'
  const at = run.commit ? ` at ${run.commit.slice(0, 7)}` : ''
  return `read ${run.repo}${at}`
}

function counts(run: InvestigatorRun): string {
  const c = run.counts
  const parts = [
    c.added ? `${c.added} new hypothes${c.added === 1 ? 'is' : 'es'}` : '',
    c.updated ? `${c.updated} updated` : '',
    c.timeline ? `${c.timeline} timeline entr${c.timeline === 1 ? 'y' : 'ies'}` : '',
    c.signals ? `${c.signals} new signal${c.signals === 1 ? '' : 's'}` : '',
  ].filter(Boolean)
  return parts.join(', ')
}

/** The card's title: which agent and what for. */
function title(run: InvestigatorRun, statements: Map<string, string>): string {
  if (run.profile !== 'reproducer') return `incident-investigator · run ${run.number}`
  const target = run.hypothesis_id
    ? `“${statements.get(run.hypothesis_id) ?? 'a hypothesis'}”`
    : 'the root cause'
  return `bug-reproducer · a failing test for ${target}`
}

/** Agents (INC-FR-03, 06; design S6.0): the investigator's and the reproducer's runs, newest
 * first; the live log in the right panel. */
export function AgentsTab({ item }: { item: Investigation }) {
  const runs = useRuns(item.id)
  const hypotheses = useHypotheses(item.id)
  const statements = new Map((hypotheses.data?.items ?? []).map((h) => [h.id, h.statement]))
  const [picked, setPicked] = useState<string | null>(null)
  const items = runs.data?.items ?? []
  const shown = items.find((r) => r.id === picked) ?? items[0]
  return (
    <div className="flex max-w-3xl flex-col gap-3 text-[13px]">
      {runs.isPending && <p className="text-zinc-500">Loading…</p>}
      {runs.data && items.length === 0 && (
        <p className="rounded-lg border border-dashed border-zinc-300 px-4 py-8 text-center text-zinc-500 dark:border-zinc-700">
          No runs yet. Investigate from the Signals tab, or write a failing test from the root
          cause.
        </p>
      )}
      <ul className="flex flex-col gap-3">
        {items.map((run) => (
          <li key={run.id}>
            <button
              type="button"
              aria-label={title(run, statements)}
              aria-pressed={shown?.id === run.id}
              onClick={() => setPicked(run.id)}
              className={cn(
                'flex w-full flex-col gap-1.5 rounded-lg border p-4 text-left',
                shown?.id === run.id
                  ? 'border-indigo-300 dark:border-indigo-700'
                  : 'border-zinc-200 hover:border-zinc-300 dark:border-zinc-800',
              )}
            >
              <span className="flex items-center gap-2">
                <span className="min-w-0 flex-1 font-semibold">{title(run, statements)}</span>
                {run.repro ? (
                  <VerdictChip repro={run.repro} />
                ) : (
                  <span
                    className={cn(
                      'rounded-full px-2 py-0.5 text-[11px] font-semibold',
                      STATUS[run.status].tone,
                    )}
                  >
                    {STATUS[run.status].label}
                  </span>
                )}
              </span>
              {run.summary && (
                <span className="text-zinc-700 dark:text-zinc-300">{run.summary}</span>
              )}
              {run.reason && <span className="text-red-700 dark:text-red-400">{run.reason}</span>}
              {counts(run) && <span className="text-xs text-zinc-500">{counts(run)}</span>}
              {run.profile === 'reproducer' && <ReproDetails run={run} />}
              <span className="text-xs text-zinc-500">
                {[
                  time(run.started_at),
                  'Opus',
                  run.cost_usd !== null ? `$${run.cost_usd.toFixed(2)}` : null,
                  minutes(run),
                  run.profile === 'reproducer' ? null : readLine(run),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
              {run.repo_note && <span className="text-xs text-zinc-500">{run.repo_note}</span>}
            </button>
          </li>
        ))}
      </ul>
      {shown && (
        <DetailsPanel>
          <RunLog run={shown} />
        </DetailsPanel>
      )}
    </div>
  )
}

function RunLog({ run }: { run: InvestigatorRun }) {
  const log = useRunLog(run.agent_run_id)
  const reproducer = run.profile === 'reproducer'
  const who = reproducer ? 'Reproducer' : 'Investigator'
  const lines = (log.data?.items ?? []).flatMap((line) => {
    const p = line.payload as Record<string, unknown>
    const at = time(line.at)
    if (line.kind === 'message' && typeof p['text'] === 'string') {
      const text = String(p['text'])
      return text.startsWith('Instructions:') ? [] : [{ at, text }]
    }
    if (line.kind === 'tool_call') {
      const input = (p['input'] ?? {}) as Record<string, unknown>
      const what = input['command'] ?? input['file_path'] ?? input['pattern'] ?? input['nrql'] ?? ''
      return [{ at, text: `${String(p['tool'])} ${String(what)}`.trim() }]
    }
    if (line.kind === 'warning' && typeof p['message'] === 'string') {
      return [{ at, text: String(p['message']) }]
    }
    if (line.kind === 'approval_resolved' && p['decision'] === 'denied') {
      return [{ at, text: `Denied ${String(p['tool'])}${reproducer ? '' : ': read-only'}` }]
    }
    return []
  })
  return (
    <section aria-label={`${who} log`} className="flex flex-col gap-3 p-4 text-[13px]">
      <h3 className="flex items-center gap-2 text-xs font-semibold tracking-wide text-zinc-500 uppercase">
        {who} · run {run.number} log
        {run.status === 'running' && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
      </h3>
      <ol aria-label="Live log" className="flex flex-col gap-1.5">
        {lines.length === 0 && <li className="text-zinc-500">Starting…</li>}
        {lines.slice(-60).map((l, n) => (
          <li key={n} className="flex gap-2">
            <span className="w-10 shrink-0 font-mono text-xs text-zinc-500">{l.at}</span>
            <span className="min-w-0 break-words">{l.text}</span>
          </li>
        ))}
      </ol>
      <p className="border-t border-zinc-200 pt-3 text-xs text-zinc-500 dark:border-zinc-800">
        {reproducer
          ? 'In its own worktree: test runners and local git run without asking; anything else asks. Nothing is pushed.'
          : 'Read-only: write tools of New Relic, Slack, incident.io, Jira and GitHub are denied.'}
      </p>
      <Link
        to={`/agents?run=${run.agent_run_id}`}
        className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
      >
        Open the run in Agents
      </Link>
    </section>
  )
}
