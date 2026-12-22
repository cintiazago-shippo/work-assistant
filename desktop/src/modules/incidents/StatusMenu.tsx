import { useState } from 'react'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { Dialog } from '@/shared/ui/Dialog'

import { type Investigation, type InvestigationEdit, type Status, useResolve } from './api'
import { STATUS_LABEL } from './format'
import { FIELD } from './IncidentsPage'

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

function moveLabel(item: Investigation, to: Status): string {
  if (to === 'resolved') return 'Resolve…'
  if (to === 'closed') return 'Close'
  if (to === 'investigating' && (item.status === 'resolved' || item.status === 'closed')) {
    return 'Reopen (investigating)'
  }
  return STATUS_LABEL[to]
}

/** The header's status menu (S6.4): the moves the server allows; *Resolve…* opens the dialog. */
export function StatusMenu({
  item,
  save,
}: {
  item: Investigation
  save: (body: InvestigationEdit) => void
}) {
  const [resolving, setResolving] = useState(false)
  return (
    <>
      <label className="flex items-center">
        <span className="sr-only">Status</span>
        <select
          value={item.status}
          onChange={(e) => {
            const to = e.target.value as Status
            if (to === 'resolved') setResolving(true)
            else save({ status: to })
          }}
          className={cn(FIELD, 'h-7 rounded-full text-xs font-semibold')}
        >
          <option value={item.status}>{STATUS_LABEL[item.status]}</option>
          {item.allowed_moves.map((s) => (
            <option key={s} value={s}>
              {moveLabel(item, s)}
            </option>
          ))}
        </select>
      </label>
      {resolving && <ResolveDialog item={item} onClose={() => setResolving(false)} />}
    </>
  )
}

/** Resolve (F2 "Resolving", design S6.0): the root cause, prefilled, or "Root cause unknown". */
export function ResolveDialog({ item, onClose }: { item: Investigation; onClose: () => void }) {
  const resolve = useResolve(item)
  const [unknown, setUnknown] = useState(false)
  const [text, setText] = useState(item.root_cause_md ?? '')
  const ready = unknown || text.trim().length > 0
  return (
    <Dialog title={`Resolve #${item.number}`} onClose={onClose} className="max-w-lg">
      <form
        className="flex flex-col gap-3 text-[13px]"
        onSubmit={(e) => {
          e.preventDefault()
          if (!ready) return
          resolve.mutate({ root_cause_md: unknown ? null : text, unknown }, { onSuccess: onClose })
        }}
      >
        <fieldset className="flex flex-col gap-2">
          <legend className="sr-only">Root cause</legend>
          <label className="flex items-center gap-2">
            <input type="radio" checked={!unknown} onChange={() => setUnknown(false)} />
            Write the root cause
          </label>
          {!unknown && (
            <label className="flex flex-col gap-1 pl-6">
              <span className="sr-only">Root cause text</span>
              <textarea
                data-autofocus
                rows={4}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="What caused it…"
                className="resize-y rounded-md border border-zinc-300 bg-transparent px-2.5 py-2 outline-none focus:border-indigo-500 dark:border-zinc-700"
              />
            </label>
          )}
          <label className="flex items-center gap-2">
            <input type="radio" checked={unknown} onChange={() => setUnknown(true)} />
            Root cause unknown
          </label>
        </fieldset>
        {resolve.isError && (
          <p role="alert" className="text-red-700 dark:text-red-400">
            {message(resolve.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!ready || resolve.isPending}>
            Resolve
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
