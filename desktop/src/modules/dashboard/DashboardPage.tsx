import { Link } from 'react-router'

import { useModules } from '@/shared/modules/context'
import type { QuickAction, WidgetDefinition } from '@/shared/modules/types'
import { Button } from '@/shared/ui/Button'

import { WidgetFrame } from './WidgetFrame'

export function greeting(now: Date = new Date()): string {
  const hour = now.getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  return 'Good evening'
}

function QuickActionButton({ action }: { action: QuickAction }) {
  if (action.component) {
    const Own = action.component
    return <Own />
  }
  const Icon = action.icon
  const content = (
    <>
      <Icon className="size-3.5" aria-hidden />
      {action.label}
      {action.shortcut && <span className="text-xs text-zinc-400">{action.shortcut}</span>}
    </>
  )
  if (action.to) {
    return (
      <Link
        to={action.to}
        className="inline-flex h-8 items-center gap-1.5 rounded-md bg-zinc-100 px-3 text-[13px] font-medium hover:bg-zinc-200 dark:bg-zinc-800 dark:hover:bg-zinc-700"
      >
        {content}
      </Link>
    )
  }
  return <Button onClick={action.run}>{content}</Button>
}

/**
 * The home screen (F1): greeting, quick actions and the widgets every module contributes
 * (DSH-FR-01, 03). Widgets refresh live through their modules' events (DSH-FR-04).
 */
export function DashboardPage() {
  const modules = useModules()
  const widgets: WidgetDefinition[] = modules
    .flatMap((m) => m.widgets ?? [])
    .sort((a, b) => a.order - b.order)
  const actions: QuickAction[] = modules
    .flatMap((m) => m.quickActions ?? [])
    .sort((a, b) => a.order - b.order)
  const today = new Date().toLocaleDateString('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  })

  return (
    <div className="mx-auto max-w-6xl space-y-5 py-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">{greeting()}</h2>
          <p className="text-zinc-500">{today}</p>
        </div>
        {actions.length > 0 && (
          <nav aria-label="Quick actions" className="flex flex-wrap gap-2">
            {actions.map((action) => (
              <QuickActionButton key={action.id} action={action} />
            ))}
          </nav>
        )}
      </div>
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {widgets.map((widget) => (
          <WidgetFrame key={widget.id} widget={widget} />
        ))}
      </div>
    </div>
  )
}
