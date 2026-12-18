import { useState } from 'react'

import type { PeriodRanges } from './periods'
import { useSaveWhatsNext, useWhatsNext } from './api'

const MAX = 1000

/** "What's next" for the closing slide, saved for the period shown (M3.5-D26, S3.5.5). */
export function WhatsNext({ period, label }: { period: PeriodRanges; label: string }) {
  const saved = useWhatsNext(period)
  const stored = saved.data?.text ?? ''
  // a new period or a newly loaded text starts the form again
  return (
    <WhatsNextForm
      key={`${period.current.from}:${stored}`}
      period={period}
      label={label}
      stored={stored}
    />
  )
}

function WhatsNextForm({
  period,
  label,
  stored,
}: {
  period: PeriodRanges
  label: string
  stored: string
}) {
  const save = useSaveWhatsNext(period)
  const [text, setText] = useState(stored)
  const dirty = text.trim() !== stored.trim()
  return (
    <section
      aria-label="What's next"
      className="flex flex-col gap-2 rounded-xl border border-zinc-200 px-4 py-3.5 dark:border-zinc-800"
    >
      <div className="flex items-baseline gap-2">
        <h2 className="flex-1 text-[11px] font-semibold tracking-wide text-zinc-500 uppercase">
          What&apos;s next
        </h2>
        <span className="text-xs text-zinc-500">For the closing slide · {label}</span>
      </div>
      <form
        className="flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(text)
        }}
      >
        <textarea
          aria-label="What's next for the closing slide"
          rows={3}
          maxLength={MAX}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="What you'll take on next, in a sentence or two."
          className="resize-y rounded-md border border-zinc-300 px-2.5 py-2 text-[13px] text-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
        />
        <div className="flex items-center gap-2">
          <button
            type="submit"
            disabled={!dirty || save.isPending}
            className="h-7 rounded-md bg-indigo-600 px-2.5 text-xs font-medium text-white disabled:opacity-40"
          >
            Save
          </button>
          <span className="text-xs text-zinc-500" role="status">
            {save.isError
              ? save.error.message
              : save.isSuccess && !dirty
                ? 'Saved'
                : `${text.length.toLocaleString('en-US')} / ${MAX.toLocaleString('en-US')}`}
          </span>
        </div>
      </form>
    </section>
  )
}
