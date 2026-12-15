import { type ReactNode, useId } from 'react'

import { cn } from './cn'

export interface Tab<T extends string> {
  id: T
  label: string
  /** Shown after the label, e.g. a count. */
  badge?: ReactNode
}

/** ARIA tabs: arrow keys, Home and End move between tabs; the panel follows `value`. */
export function Tabs<T extends string>({
  label,
  tabs,
  value,
  onChange,
  children,
}: {
  label: string
  tabs: Tab<T>[]
  value: T
  onChange: (id: T) => void
  children: ReactNode
}) {
  const base = useId()
  const tabId = (id: T) => `${base}-tab-${id}`
  const panelId = `${base}-panel`

  const onKeyDown = (event: React.KeyboardEvent) => {
    const at = tabs.findIndex((t) => t.id === value)
    let next: number
    if (event.key === 'ArrowRight') next = (at + 1) % tabs.length
    else if (event.key === 'ArrowLeft') next = (at - 1 + tabs.length) % tabs.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = tabs.length - 1
    else return
    event.preventDefault()
    const tab = tabs[next]
    if (!tab) return
    onChange(tab.id)
    document.getElementById(tabId(tab.id))?.focus()
  }

  return (
    <div>
      <div
        role="tablist"
        aria-label={label}
        onKeyDown={onKeyDown}
        className="flex gap-1 border-b border-zinc-200 dark:border-zinc-800"
      >
        {tabs.map((tab) => {
          const selected = tab.id === value
          return (
            <button
              key={tab.id}
              id={tabId(tab.id)}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={panelId}
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(tab.id)}
              className={cn(
                '-mb-px border-b-2 px-2.5 py-2 text-[13px]',
                selected
                  ? 'border-indigo-600 font-medium text-zinc-900 dark:text-zinc-50'
                  : 'border-transparent text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200',
              )}
            >
              {tab.label}
              {tab.badge !== undefined && (
                <span className="ml-1 text-zinc-400 dark:text-zinc-500">{tab.badge}</span>
              )}
            </button>
          )
        })}
      </div>
      <div id={panelId} role="tabpanel" aria-labelledby={tabId(value)} className="pt-4">
        {children}
      </div>
    </div>
  )
}
