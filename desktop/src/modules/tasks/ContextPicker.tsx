import { ChevronDown } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import type { ContextDoc } from './api'
import { KindBadge, sizeText } from './ContextTab'

/** The ids ticked for a run: everything unless I untick some (M3-D20). */
export function chosenIds(docs: ContextDoc[], unticked: Set<string>): string[] | undefined {
  if (docs.length === 0) return undefined
  return docs.filter((d) => !unticked.has(d.id)).map((d) => d.id)
}

function sizeOf(doc: ContextDoc): string {
  if (doc.file && doc.file.type !== 'text') return sizeText(doc.file.size)
  return `${(doc.last_read?.chars ?? 0).toLocaleString('en-US').replaceAll(',', ' ')} characters`
}

/**
 * "Context: 3 of 5 documents ▾": which of the task's documents go to this run. Unticked
 * ones stay on the task.
 */
export function ContextPicker({
  taskId,
  docs,
  unticked,
  onChange,
}: {
  taskId: string
  docs: ContextDoc[]
  unticked: Set<string>
  onChange: (unticked: Set<string>) => void
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  if (docs.length === 0) {
    return (
      <span className="text-xs text-zinc-500">
        No context documents ·{' '}
        <Link
          to={`/tasks/${taskId}?tab=context`}
          className="text-indigo-600 hover:underline dark:text-indigo-400"
        >
          Add in the Context tab
        </Link>
      </span>
    )
  }
  const ticked = docs.length - docs.filter((d) => unticked.has(d.id)).length
  const toggle = (id: string) => {
    const next = new Set(unticked)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    onChange(next)
  }

  return (
    <div
      ref={root}
      className="relative"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation()
          setOpen(false)
        }
      }}
    >
      <Button
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((o) => !o)}
        className="border border-indigo-200 bg-indigo-50 text-indigo-800 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950 dark:text-indigo-200"
      >
        Context: {ticked} of {docs.length} documents
        <ChevronDown className="size-3.5" aria-hidden />
      </Button>
      {open && (
        <div
          role="dialog"
          aria-label="Context for this run"
          className="absolute top-full left-0 z-30 mt-1 w-[30rem] space-y-0.5 rounded-lg border border-zinc-200 bg-white p-2 shadow-lg dark:border-zinc-800 dark:bg-zinc-950"
        >
          <div className="flex items-center px-2 pt-1 pb-1.5">
            <span className="flex-1 text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
              Context for this run
            </span>
            <button
              type="button"
              className="text-xs text-indigo-600"
              onClick={() => onChange(new Set())}
            >
              All
            </button>
            <span className="px-1.5 text-zinc-300">·</span>
            <button
              type="button"
              className="text-xs text-indigo-600"
              onClick={() => onChange(new Set(docs.map((d) => d.id)))}
            >
              None
            </button>
          </div>
          {docs.map((doc) => {
            const on = !unticked.has(doc.id)
            return (
              <label
                key={doc.id}
                className={cn(
                  'flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5',
                  on && 'bg-indigo-50/60 dark:bg-indigo-950/40',
                )}
              >
                <input
                  type="checkbox"
                  checked={on}
                  onChange={() => toggle(doc.id)}
                  aria-label={doc.title}
                  className="size-4 accent-indigo-600"
                />
                <KindBadge doc={doc} small />
                <span className="min-w-0 flex-1 truncate text-[13px]">{doc.title}</span>
                <span className="shrink-0 text-[11px] text-zinc-400">{sizeOf(doc)}</span>
              </label>
            )
          })}
          <div className="mt-1 flex justify-between border-t border-zinc-100 px-2 pt-2 text-xs text-zinc-500 dark:border-zinc-900">
            <span>Unticked ones stay on the task.</span>
            <Link
              to={`/tasks/${taskId}?tab=context`}
              className="text-indigo-600 hover:underline dark:text-indigo-400"
            >
              Manage in Context →
            </Link>
          </div>
        </div>
      )}
    </div>
  )
}
