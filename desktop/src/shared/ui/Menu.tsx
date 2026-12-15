import { type ReactNode, useEffect, useId, useRef, useState } from 'react'

import { cn } from './cn'

export interface MenuItem {
  id: string
  label: ReactNode
  disabled?: boolean
  onSelect: () => void
}

/**
 * A button that opens a list of actions (ARIA menu button): arrow keys move, Enter picks,
 * Esc or a click outside closes. `open`/`onOpenChange` let a shortcut open it.
 */
export function Menu({
  label,
  trigger,
  items,
  open: controlled,
  onOpenChange,
  className,
  align = 'start',
}: {
  /** Accessible name of the trigger. */
  label: string
  trigger: ReactNode
  items: MenuItem[]
  open?: boolean
  onOpenChange?: (open: boolean) => void
  className?: string
  align?: 'start' | 'end'
}) {
  const [own, setOwn] = useState(false)
  const open = controlled ?? own
  const setOpen = (value: boolean) => {
    setOwn(value)
    onOpenChange?.(value)
  }
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const menuId = useId()

  useEffect(() => {
    if (!open) return
    const first = root.current?.querySelector<HTMLElement>('[role="menuitem"]:not([disabled])')
    first?.focus()
    const onDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- setOpen is stable enough here
  }, [open])

  const onKeyDown = (event: React.KeyboardEvent) => {
    const entries = [
      ...(root.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled])') ?? []),
    ]
    const at = entries.indexOf(document.activeElement as HTMLElement)
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      event.stopPropagation()
      const step = event.key === 'ArrowDown' ? 1 : -1
      entries[(at + step + entries.length) % entries.length]?.focus()
    } else if (event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      setOpen(false)
      button.current?.focus()
    } else if (event.key === 'Tab') {
      setOpen(false)
    }
  }

  return (
    <div ref={root} className={cn('relative inline-block', className)} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={(event) => {
          event.stopPropagation()
          setOpen(!open)
        }}
        className="inline-flex items-center rounded"
      >
        {trigger}
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          aria-label={label}
          className={cn(
            'absolute top-full z-30 mt-1 min-w-40 rounded-lg border border-zinc-200 bg-white py-1 shadow-lg dark:border-zinc-800 dark:bg-zinc-900',
            align === 'end' ? 'right-0' : 'left-0',
          )}
        >
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              onClick={(event) => {
                event.stopPropagation()
                setOpen(false)
                item.onSelect()
                button.current?.focus()
              }}
              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] outline-none hover:bg-zinc-100 focus:bg-zinc-100 disabled:opacity-40 dark:hover:bg-zinc-800 dark:focus:bg-zinc-800"
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
