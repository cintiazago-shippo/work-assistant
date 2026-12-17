import { X } from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef } from 'react'

import { cn } from './cn'

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'

/**
 * A modal dialog (specs/08): focus moves into it (to `data-autofocus` if an element has it,
 * else the first field or button) and stays there, Esc or the backdrop closes it, and focus
 * goes back to where it was.
 */
export function Dialog({
  title,
  onClose,
  children,
  className,
  header,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  className?: string
  /** Replaces the title bar; its heading takes `titleId` (e.g. the start-of-day panel). */
  header?: (titleId: string) => ReactNode
}) {
  const panel = useRef<HTMLDivElement>(null)
  const titleId = useId()
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  }, [onClose])

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    const node = panel.current
    const first =
      node?.querySelector<HTMLElement>('[data-autofocus]') ??
      node?.querySelector<HTMLElement>('[autofocus], ' + FOCUSABLE)
    ;(first ?? node)?.focus()
    return () => before?.focus?.()
  }, [])

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.stopPropagation()
      close.current()
      return
    }
    if (event.key !== 'Tab' || !panel.current) return
    const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)]
    if (items.length === 0) return
    const first = items[0]
    const last = items[items.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last?.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first?.focus()
    }
  }

  return (
    <div
      className="fixed inset-0 z-40 flex items-start justify-center bg-zinc-950/30 pt-[12vh]"
      onMouseDown={(event) => event.target === event.currentTarget && close.current()}
    >
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onKeyDown={onKeyDown}
        className={cn(
          'w-full max-w-lg rounded-xl border border-zinc-200 bg-white shadow-xl outline-none dark:border-zinc-800 dark:bg-zinc-950',
          className,
        )}
      >
        {header ? (
          header(titleId)
        ) : (
          <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-3 dark:border-zinc-900">
            <h2 id={titleId} className="text-sm font-semibold">
              {title}
            </h2>
            <button
              type="button"
              aria-label="Close"
              onClick={() => close.current()}
              className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
            >
              <X className="size-4" aria-hidden />
            </button>
          </div>
        )}
        {header ? children : <div className="p-4">{children}</div>}
      </div>
    </div>
  )
}
