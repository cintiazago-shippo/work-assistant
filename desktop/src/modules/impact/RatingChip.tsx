import { CircleAlert, Info, Loader2 } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'

import { cn } from '@/shared/ui/cn'

import { type ComplexityLevel, type Rating, useLevels, useRate, useSetMyLevel } from './api'

/** Labels and chip colours, lightest to darkest (F8 "The complexity rating"). */
export const LEVELS: { id: ComplexityLevel; label: string; chip: string }[] = [
  { id: 'low', label: 'Low', chip: 'bg-indigo-100 text-indigo-800' },
  { id: 'medium', label: 'Medium', chip: 'bg-indigo-300 text-indigo-950' },
  { id: 'high', label: 'High', chip: 'bg-indigo-500 text-white' },
  { id: 'very_high', label: 'Very high', chip: 'bg-indigo-900 text-white' },
]

export const level = (id: string | null | undefined) => LEVELS.find((l) => l.id === id)

/** Hardest first; unrated last. */
export const weight = (id: string | null | undefined) =>
  ({ low: 1, medium: 2, high: 3, very_high: 5 })[id ?? ''] ?? 0

export const chipBase =
  'inline-flex h-6 items-center gap-1 whitespace-nowrap rounded-md px-2 text-[11px] font-bold'

interface Rated {
  id: string
  version: number
  title: string
  rating: Rating
}

/**
 * A PR's or ticket's complexity (IMP-FR-04, IMP-FR-05): the level chip, or *Rating…* /
 * *Rate*; the chip opens the rating popover with *My level*, *Clear my level* and *Re-rate*.
 */
export function RatingChip({ item }: { item: Rated }) {
  const rate = useRate()
  const r = item.rating
  const failed = r.state === 'failed'

  if (r.state === 'rating' || (rate.isPending && r.state !== 'rated')) {
    return (
      <span
        className={cn(
          chipBase,
          'bg-zinc-100 font-medium text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
        )}
        role="status"
      >
        <Loader2 className="size-3 animate-spin" aria-hidden />
        Rating…
      </span>
    )
  }
  if (r.state !== 'rated') {
    return (
      <div>
        <button
          type="button"
          onClick={() => rate.mutate(item.id)}
          aria-label={`Rate ${item.title}`}
          title={failed ? `The rating failed: ${r.error}` : 'Rate its complexity with the AI'}
          className={cn(
            chipBase,
            'border border-dashed bg-white font-semibold dark:bg-zinc-950',
            failed
              ? 'border-amber-500 text-amber-700 dark:text-amber-400'
              : 'border-indigo-300 text-indigo-700 dark:text-indigo-300',
          )}
        >
          {failed && <CircleAlert className="size-3" aria-hidden />}
          Rate
        </button>
        {rate.error && (
          <p className="mt-1 max-w-48 text-xs text-amber-700">{errorText(rate.error)}</p>
        )}
      </div>
    )
  }
  return <RatedChip item={item} />
}

function RatedChip({ item }: { item: Rated }) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const id = useId()
  const r = item.rating
  const shown = level(r.level)

  useEffect(() => {
    if (!open) return
    root.current?.querySelector<HTMLElement>('[data-autofocus]')?.focus()
    const onDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  return (
    <div
      ref={root}
      className="relative inline-block"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && open) {
          event.preventDefault()
          event.stopPropagation()
          setOpen(false)
          button.current?.focus()
        }
      }}
    >
      <button
        ref={button}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={`Complexity of ${item.title}: ${shown?.label ?? 'unrated'}${r.my_level ? ', rated by me' : ''}`}
        onClick={() => setOpen(!open)}
        className={cn(
          chipBase,
          shown?.chip,
          open && 'ring-2 ring-indigo-600 ring-offset-2 dark:ring-offset-zinc-950',
        )}
      >
        {shown?.label}
        {r.my_level && <span className="font-medium">· me</span>}
      </button>
      {open && <RatingPopover id={id} item={item} />}
    </div>
  )
}

function RatingPopover({ id, item }: { id: string; item: Rated }) {
  return (
    <section
      id={id}
      role="dialog"
      aria-label={`Complexity of ${item.title}`}
      className="absolute top-full left-0 z-30 mt-1 flex w-[340px] flex-col gap-2.5 rounded-lg border border-zinc-200 bg-white p-3.5 text-left font-normal shadow-lg dark:border-zinc-800 dark:bg-zinc-900"
    >
      <RatingDetails item={item} />
    </section>
  )
}

/**
 * A rated item's level, reason, model and cost, *My level*, *Clear my level* and *Re-rate*:
 * in the popover and in the delivery panel (IMP-FR-18).
 */
export function RatingDetails({ item }: { item: Rated }) {
  const rate = useRate()
  const setMine = useSetMyLevel()
  const [definitions, setDefinitions] = useState(false)
  const r = item.rating
  const shown = level(r.level)
  const ai = level(r.ai_level)
  const error = setMine.error ?? rate.error

  return (
    <>
      <div className="flex items-center gap-2">
        <span className={cn(chipBase, shown?.chip)}>{shown?.label}</span>
        <span className="flex-1 text-xs text-zinc-600 dark:text-zinc-400">
          {r.my_level ? (
            <span className="text-amber-700 dark:text-amber-400">
              rated by me{ai ? ` (AI said ${ai.label})` : ''}
            </span>
          ) : (
            'rated by the AI'
          )}
        </span>
        <button
          type="button"
          aria-label="What the levels mean"
          aria-expanded={definitions}
          onClick={() => setDefinitions(!definitions)}
          className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <Info className="size-4" aria-hidden />
        </button>
      </div>
      {definitions && <Definitions />}
      {r.reason && (
        <p className="text-[13px] leading-snug text-zinc-800 dark:text-zinc-200">
          <span className="text-zinc-500">AI:</span> {r.reason}
        </p>
      )}
      <span className="text-xs text-zinc-500">
        {[
          r.model,
          r.rated_at &&
            `rated ${new Date(r.rated_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}`,
          `$${r.cost_usd.toFixed(2)}`,
        ]
          .filter(Boolean)
          .join(' · ')}
      </span>
      {r.error && (
        <p className="text-xs text-amber-700 dark:text-amber-400">Last re-rate failed: {r.error}</p>
      )}
      <div role="group" aria-label="My level" className="flex flex-col gap-1.5">
        <span className="text-xs text-zinc-500">My level</span>
        <div className="flex gap-1">
          {LEVELS.map((l, i) => {
            const pressed = r.my_level === l.id
            return (
              <button
                key={l.id}
                type="button"
                aria-pressed={pressed}
                data-autofocus={i === 0 ? true : undefined}
                disabled={setMine.isPending}
                onClick={() => setMine.mutate({ id: item.id, level: l.id, version: item.version })}
                className={cn(
                  'h-[30px] flex-1 rounded-md border text-xs',
                  pressed
                    ? 'border-indigo-300 bg-indigo-50 font-semibold text-indigo-800 dark:border-indigo-700 dark:bg-indigo-950 dark:text-indigo-200'
                    : 'border-zinc-200 bg-white text-zinc-800 hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200',
                )}
              >
                {l.label}
              </button>
            )
          })}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5 border-t border-zinc-100 pt-2.5 dark:border-zinc-800">
        <button
          type="button"
          className={smallButton}
          disabled={!r.my_level || setMine.isPending}
          onClick={() => setMine.mutate({ id: item.id, level: null, version: item.version })}
        >
          Clear my level
        </button>
        <button
          type="button"
          className={smallButton}
          disabled={rate.isPending}
          onClick={() => rate.mutate(item.id)}
        >
          Re-rate
        </button>
        <span className="flex-1" />
        <span className="text-[11px] text-zinc-500">Re-rate keeps my level</span>
      </div>
      {error && <p className="text-xs text-amber-700 dark:text-amber-400">{errorText(error)}</p>}
    </>
  )
}

const smallButton =
  'h-[30px] whitespace-nowrap rounded-md border border-zinc-200 bg-white px-2.5 text-xs text-zinc-800 hover:bg-zinc-50 disabled:opacity-40 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200'

function Definitions() {
  const levels = useLevels()
  if (!levels.data) return null
  return (
    <dl className="flex flex-col gap-1.5 rounded-md bg-zinc-50 p-2.5 text-xs leading-snug text-zinc-700 dark:bg-zinc-950 dark:text-zinc-300">
      {levels.data.map((l) => (
        <div key={l.level}>
          <dt className="inline font-semibold">{l.label}</dt> ·{' '}
          <dd className="inline">{l.definition}</dd>
        </div>
      ))}
    </dl>
  )
}

function errorText(error: unknown): string {
  if (error && typeof error === 'object' && 'message' in error) return String(error.message)
  return 'Something went wrong'
}

/** "Rating 12 of 180 · $1.40 of $5 today" while ratings wait or go (M3.5-D17). */
export function ratingLine(
  p:
    | {
        waiting: number
        rating: number
        rated: number
        failed: number
        spent_today_usd: number
        daily_cap_usd: number
      }
    | null
    | undefined,
): string | null {
  if (!p || p.waiting + p.rating === 0) return null
  const total = p.waiting + p.rating + p.rated + p.failed
  return `Rating ${p.rated} of ${total} · $${p.spent_today_usd.toFixed(2)} of $${p.daily_cap_usd.toFixed(0)} today`
}
