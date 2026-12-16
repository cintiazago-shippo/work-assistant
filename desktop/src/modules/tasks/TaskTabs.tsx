import { Bot, ExternalLink, Trash2 } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, useState } from 'react'
import { Link } from 'react-router'

import { ApiError } from '@/shared/api/client'
import { isMac } from '@/shared/lib/platform'
import { useUndo } from '@/shared/lib/undo'
import { Button } from '@/shared/ui/Button'
import { UndoToast } from '@/shared/ui/UndoToast'

import {
  type PullRequest,
  type Outcome,
  type OutcomeKind,
  type Task,
  useAddOutcome,
  useEditTask,
  useRemoveOutcome,
  useTaskRuns,
} from './api'
import { ago, OUTCOME_KINDS } from './format'
import { PrBadges } from './PrStatus'

const FIELD =
  'w-full rounded-md border border-zinc-300 bg-transparent px-2.5 py-1.5 outline-none focus:border-indigo-500 dark:border-zinc-700'
const SECTION = 'text-[11px] font-semibold tracking-wide text-zinc-500 uppercase'

/** ⌘Enter / Ctrl+Enter saves (and adds no line). */
function saveKey(event: KeyboardEvent) {
  const yes = event.key === 'Enter' && (isMac() ? event.metaKey : event.ctrlKey)
  if (yes) event.preventDefault()
  return yes
}

function conflict(error: Error | null): string | null {
  if (!error) return null
  if (error instanceof ApiError && error.problem.status === 412) {
    return 'Changed elsewhere — reload the task to see the latest, then edit again.'
  }
  return error.message
}

// ----------------------------------------------------------------------------- Ticket

/** The ticket as imported (M3-D10): Jira fields and the description; a manual task's
 *  description is mine to edit. */
export function Ticket({ task }: { task: Task }) {
  const jira = task.jira
  return (
    <div className="space-y-2">
      {jira && (
        <dl className="flex flex-wrap gap-x-5 gap-y-1 text-xs">
          {(
            [
              ['Jira status', jira.status],
              ['Type', jira.issue_type],
              ['Priority', jira.priority],
              ['Parent', jira.parent_key],
              ['Components', jira.components.join(', ')],
              ['Labels', jira.labels.join(', ')],
            ] as const
          )
            .filter(([, value]) => value)
            .map(([label, value]) => (
              <div key={label} className="flex gap-1">
                <dt className="text-zinc-500">{label}</dt>
                <dd className="font-medium">{value}</dd>
              </div>
            ))}
        </dl>
      )}
      {jira ? <Description text={task.description_md} /> : <DescriptionEditor task={task} />}
    </div>
  )
}

function Description({ text }: { text: string }) {
  if (!text.trim()) return <p className="text-zinc-500">The ticket has no description.</p>
  return (
    <div className="max-h-[50vh] overflow-y-auto rounded-lg bg-zinc-50 p-3 text-[13px] leading-relaxed whitespace-pre-wrap dark:bg-zinc-900/50">
      {text}
    </div>
  )
}

/** A manual task's description is mine to edit; a Jira one is read from the ticket. */
function DescriptionEditor({ task }: { task: Task }) {
  const edit = useEditTask()
  const [draft, setDraft] = useState(task.description_md)
  const dirty = draft !== task.description_md
  const save = () => dirty && edit.mutate({ task, description_md: draft })
  return (
    <div className="space-y-1">
      <textarea
        aria-label="Description"
        value={draft}
        rows={8}
        placeholder="What needs doing, acceptance criteria… (markdown)"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => saveKey(e) && save()}
        className={FIELD}
      />
      <SaveState pending={edit.isPending} dirty={dirty} error={conflict(edit.error)} />
    </div>
  )
}

function SaveState({
  pending,
  dirty,
  error,
}: {
  pending: boolean
  dirty: boolean
  error: string | null
}) {
  if (error) {
    return (
      <p role="alert" className="text-xs text-red-600 dark:text-red-400">
        {error}
      </p>
    )
  }
  return (
    <p className="text-xs text-zinc-400">
      {pending
        ? 'Saving…'
        : dirty
          ? `${isMac() ? '⌘' : 'Ctrl+'}Enter or leave the field to save`
          : 'Saved'}
    </p>
  )
}

// ----------------------------------------------------------------------------- Agents

export function AgentsTab({ task }: { task: Task }) {
  const runs = useTaskRuns(task.active_run_ids)
  if (task.active_run_ids.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 py-12 text-center text-zinc-500">
        <Bot className="size-6" aria-hidden />
        <p className="font-medium text-zinc-700 dark:text-zinc-300">No agents running</p>
        <p className="max-w-sm text-xs">
          The planner and the implementer runs for this task show here while they work.
        </p>
      </div>
    )
  }
  if (runs.isPending) return <p className="text-zinc-500">Loading…</p>
  if (runs.isError) {
    return (
      <p role="alert" className="text-red-600 dark:text-red-400">
        Could not load the runs: {runs.error.message}
      </p>
    )
  }
  return (
    <ul className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800">
      {runs.data.map((run) => (
        <li key={run.id} className="flex items-center gap-3 px-3 py-2">
          <div className="min-w-0 flex-1">
            <Link to={`/agents?run=${run.id}`} className="font-medium hover:underline">
              {run.title}
            </Link>
            <p className="text-xs text-zinc-500">
              {run.profile} · {run.status.replaceAll('_', ' ')}
              {run.started_at && ` · started ${ago(run.started_at)}`}
            </p>
          </div>
          <span className="text-xs text-zinc-500 tabular-nums">
            ${run.cost_usd.toFixed(2)} of ${run.max_cost_usd.toFixed(2)}
          </span>
        </li>
      ))}
    </ul>
  )
}

// ----------------------------------------------------------------------------- Outcomes

export function OutcomesTab({ task }: { task: Task }) {
  const add = useAddOutcome()
  const remove = useRemoveOutcome()
  const offer = useUndo((s) => s.offer)
  const [kind, setKind] = useState<OutcomeKind>('pull_request')
  const [title, setTitle] = useState('')
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!url.trim() && !text.trim()) return
    add.mutate(
      {
        taskId: task.id,
        kind,
        title: title.trim(),
        url: url.trim() || null,
        content_md: text.trim() || null,
      },
      {
        onSuccess: () => {
          setTitle('')
          setUrl('')
          setText('')
        },
      },
    )
  }

  const onRemove = (outcome: Outcome) =>
    remove.mutate(
      { taskId: task.id, outcomeId: outcome.id },
      {
        onSuccess: () =>
          offer(`Removed “${outcome.title}”`, () =>
            add.mutate({
              taskId: task.id,
              kind: outcome.kind,
              title: outcome.title,
              url: outcome.url,
              content_md: outcome.content_md,
            }),
          ),
      },
    )

  const label = (k: OutcomeKind) => OUTCOME_KINDS.find((o) => o.id === k)?.label ?? k
  // PRs first, then step summaries, then the rest (S3.6); each group oldest first.
  const rank = (o: Outcome) => (o.kind === 'pull_request' ? 0 : o.kind === 'summary' ? 1 : 2)
  const outcomes = [...task.outcomes].sort((a, b) => rank(a) - rank(b))
  const stepRun = (n: number | null | undefined) => task.steps.find((s) => s.n === n)

  return (
    <div className="space-y-5">
      {task.outcomes.length === 0 ? (
        <p className="text-zinc-500">
          No outcomes yet. Draft PRs and step summaries land here; add links by hand below.
        </p>
      ) : (
        <ul
          aria-label="Outcomes"
          className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-900 dark:border-zinc-800"
        >
          {outcomes.map((o) => (
            <li key={o.id} className="flex items-start gap-3 px-3 py-2">
              <span className="mt-0.5 w-24 shrink-0 text-xs text-zinc-500">{label(o.kind)}</span>
              <div className="min-w-0 flex-1">
                {o.url ? (
                  <a
                    href={o.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-medium hover:underline"
                  >
                    {o.title}
                    <ExternalLink className="size-3" aria-hidden />
                  </a>
                ) : (
                  <span className="font-medium">{o.title}</span>
                )}
                {o.kind === 'pull_request' && <PrLine pr={stepRun(o.step)?.pr} />}
                {o.content_md &&
                  (o.kind === 'summary' && o.source === 'agent' ? (
                    <details className="text-xs text-zinc-600 dark:text-zinc-400">
                      <summary className="cursor-pointer">Summary</summary>
                      <p className="mt-1 whitespace-pre-wrap">{o.content_md}</p>
                    </details>
                  ) : (
                    <p className="text-xs whitespace-pre-wrap text-zinc-600 dark:text-zinc-400">
                      {o.content_md}
                    </p>
                  ))}
                <p className="text-[11px] text-zinc-400">
                  {o.step ? `Step ${o.step} · ` : ''}
                  {o.source === 'agent' ? 'From an agent' : 'Added by me'} · {ago(o.created_at)}
                </p>
              </div>
              <button
                type="button"
                aria-label={`Remove ${o.title}`}
                onClick={() => onRemove(o)}
                className="rounded p-1 text-zinc-400 hover:bg-zinc-100 hover:text-red-600 dark:hover:bg-zinc-800"
              >
                <Trash2 className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={submit} aria-label="Add outcome" className="space-y-2">
        <h3 className={SECTION}>Add outcome</h3>
        <div className="flex gap-2">
          <select
            aria-label="Kind"
            value={kind}
            onChange={(e) => setKind(e.target.value as OutcomeKind)}
            className={`${FIELD} h-8 w-40 py-0`}
          >
            {OUTCOME_KINDS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
          <input
            aria-label="Link"
            placeholder="https://github.com/…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            className={`${FIELD} h-8 py-0`}
          />
        </div>
        <input
          aria-label="Outcome title"
          placeholder="Title (the link if empty)"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className={`${FIELD} h-8 py-0`}
        />
        <textarea
          aria-label="Text"
          placeholder="Or a summary, notes… (markdown)"
          value={text}
          rows={2}
          onChange={(e) => setText(e.target.value)}
          className={FIELD}
        />
        {add.isError && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400">
            {add.error.message}
          </p>
        )}
        <Button type="submit" disabled={add.isPending || (!url.trim() && !text.trim())}>
          Add outcome
        </Button>
      </form>
      <UndoToast />
    </div>
  )
}

// ----------------------------------------------------------------------------- Notes

export function NotesTab({ task }: { task: Task }) {
  const edit = useEditTask()
  const [draft, setDraft] = useState(task.notes_md)
  const dirty = draft !== task.notes_md
  const save = () => dirty && edit.mutate({ task, notes_md: draft })
  return (
    <div className="space-y-1">
      <textarea
        aria-label="Notes"
        value={draft}
        rows={14}
        placeholder="Anything to remember about this task (markdown). Only for me: never sent to Jira."
        onChange={(e) => setDraft(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => saveKey(e) && save()}
        className={FIELD}
      />
      <SaveState pending={edit.isPending} dirty={dirty} error={conflict(edit.error)} />
    </div>
  )
}

function PrLine({ pr }: { pr: PullRequest | null | undefined }) {
  if (!pr) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="font-mono text-xs text-zinc-500">
        {pr.head} → {pr.base}
      </span>
      <PrBadges pr={pr} />
    </div>
  )
}
