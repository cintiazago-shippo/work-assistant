import { ExternalLink, Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import {
  type Investigation,
  type TimelineEntry,
  useAddNote,
  useEditNote,
  useRemoveNote,
  useTimeline,
} from './api'
import { FIELD } from './IncidentsPage'

/** Who added it (P6): the dot's colour and the label read by screen readers. */
const KIND: Record<TimelineEntry['kind'], { label: string; dot: string }> = {
  source: { label: 'From a source', dot: 'bg-red-500' },
  agent: { label: 'Investigator', dot: 'bg-indigo-500' },
  me: { label: 'You', dot: 'bg-zinc-900 dark:bg-zinc-100' },
  status: { label: 'Status', dot: 'bg-zinc-400' },
}

const time = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
const day = (iso: string) =>
  new Date(iso).toLocaleDateString([], { month: 'short', day: 'numeric' })

/** The timeline as a list, oldest first (INC-FR-05); compact beside the hypotheses. */
export function TimelineList({
  item,
  compact = false,
}: {
  item: Investigation
  compact?: boolean
}) {
  const query = useTimeline(item.id)
  const entries = query.data?.items ?? []
  const days = new Set(entries.map((e) => day(e.at)))
  return (
    <div className="flex flex-col gap-3">
      {query.isPending && <p className="text-zinc-500">Loading…</p>}
      {query.isError && (
        <p role="alert" className="text-red-700 dark:text-red-400">
          The timeline couldn't be loaded.
        </p>
      )}
      {query.data && entries.length === 0 && (
        <p className="text-zinc-500">
          Nothing yet: source events, the investigator's findings, your notes and status changes
          appear here in time order.
        </p>
      )}
      <ol aria-label="Timeline" className="flex flex-col gap-2.5">
        {entries.map((e) => (
          <Entry
            key={e.id}
            entry={e}
            investigationId={item.id}
            compact={compact}
            showDay={days.size > 1}
          />
        ))}
      </ol>
      <NoteForm investigationId={item.id} />
    </div>
  )
}

function Entry({
  entry,
  investigationId,
  compact,
  showDay,
}: {
  entry: TimelineEntry
  investigationId: string
  compact: boolean
  showDay: boolean
}) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(entry.what)
  const edit = useEditNote(investigationId)
  const remove = useRemoveNote(investigationId)
  const kind = KIND[entry.kind]
  return (
    <li aria-label={`${time(entry.at)} ${entry.what}`} className="flex items-start gap-2.5">
      <span className="w-12 shrink-0 pt-px font-mono text-xs text-zinc-500">
        {showDay && !compact ? <span className="block text-[10px]">{day(entry.at)}</span> : null}
        {time(entry.at)}
      </span>
      <span className={cn('mt-1.5 size-2 shrink-0 rounded-full', kind.dot)} aria-hidden />
      <span className="sr-only">{kind.label}:</span>
      {editing ? (
        <form
          className="flex flex-1 gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (text.trim())
              edit.mutate(
                { entryId: entry.id, what: text.trim() },
                { onSuccess: () => setEditing(false) },
              )
          }}
        >
          <label className="flex flex-1">
            <span className="sr-only">Note</span>
            <input
              value={text}
              autoFocus
              onChange={(e) => setText(e.target.value)}
              className={cn(FIELD, 'flex-1')}
            />
          </label>
          <Button type="submit" className="h-8">
            Save
          </Button>
        </form>
      ) : (
        <span className="min-w-0 flex-1">
          {entry.what}
          {entry.run && !compact ? (
            <span className="text-xs text-zinc-500"> · run {entry.run}</span>
          ) : null}
          {entry.url ? (
            <a
              href={entry.url}
              target="_blank"
              rel="noreferrer"
              aria-label="Open the link"
              className="ml-1 inline-flex text-indigo-600 dark:text-indigo-400"
            >
              <ExternalLink className="size-3" aria-hidden />
            </a>
          ) : null}
        </span>
      )}
      {entry.kind === 'me' && !editing && (
        <span className="flex shrink-0 gap-0.5">
          <button
            type="button"
            aria-label={`Edit note ${entry.what}`}
            onClick={() => setEditing(true)}
            className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800"
          >
            <Pencil className="size-3.5" aria-hidden />
          </button>
          <button
            type="button"
            aria-label={`Remove note ${entry.what}`}
            onClick={() => remove.mutate(entry.id)}
            className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800"
          >
            <Trash2 className="size-3.5" aria-hidden />
          </button>
        </span>
      )}
    </li>
  )
}

function NoteForm({ investigationId }: { investigationId: string }) {
  const add = useAddNote(investigationId)
  const [text, setText] = useState('')
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        const value = text.trim()
        if (!value) return
        const link = /^https?:\/\/\S+$/.test(value) ? value : null
        add.mutate({ what: value, url: link }, { onSuccess: () => setText('') })
      }}
    >
      <label className="flex">
        <span className="sr-only">Add a note</span>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Add a note or paste a link…"
          className={cn(FIELD, 'flex-1')}
        />
      </label>
      {add.isError && (
        <p role="alert" className="mt-1 text-xs text-red-700 dark:text-red-400">
          {add.error instanceof Error ? add.error.message : String(add.error)}
        </p>
      )}
    </form>
  )
}

/** The Timeline tab (INC-FR-05): every entry in time order, with a legend. */
export function TimelineTab({ item }: { item: Investigation }) {
  return (
    <div className="flex max-w-3xl flex-col gap-4 text-[13px]">
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-500">
        {Object.values(KIND).map((k) => (
          <span key={k.label} className="inline-flex items-center gap-1.5">
            <span className={cn('size-2 rounded-full', k.dot)} aria-hidden />
            {k.label}
          </span>
        ))}
      </p>
      <TimelineList item={item} />
    </div>
  )
}
