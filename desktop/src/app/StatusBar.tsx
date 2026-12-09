import { useHealth } from '@/shared/api/health'
import { useLiveState } from '@/shared/events/live'
import { useModules } from '@/shared/modules/context'
import type { LiveState } from '@/shared/events/types'
import { StatusDot, type Tone } from '@/shared/ui/StatusDot'

const LIVE: Record<LiveState, { tone: Tone; label: string }> = {
  connecting: { tone: 'idle', label: 'Updates: connecting' },
  live: { tone: 'ok', label: 'Live' },
  reconnecting: { tone: 'warn', label: 'Updates: reconnecting' },
}

export function StatusBar() {
  const health = useHealth()
  const live = useLiveState((s) => s.state)
  const items = useModules().flatMap((m) => m.statusItems ?? [])

  let backend: { tone: Tone; label: string }
  let database: { tone: Tone; label: string }
  if (health.isPending) {
    backend = { tone: 'idle', label: 'Backend: connecting' }
    database = { tone: 'idle', label: 'Database: —' }
  } else if (health.isError) {
    backend = { tone: 'error', label: 'Backend: unreachable' }
    database = { tone: 'idle', label: 'Database: —' }
  } else {
    backend = { tone: 'ok', label: `Backend: ${health.data.version}` }
    database =
      health.data.database === 'ok'
        ? { tone: 'ok', label: 'Database: ok' }
        : { tone: 'error', label: `Database: ${health.data.database.replace('_', ' ')}` }
  }

  return (
    <footer
      className="flex h-7 shrink-0 items-center gap-4 border-t border-zinc-200 px-3 text-[11px] text-zinc-500 dark:border-zinc-800 dark:text-zinc-400"
      aria-label="Status"
    >
      <StatusDot {...backend} />
      <StatusDot {...database} />
      <StatusDot {...LIVE[live]} />
      {items.map((Item, index) => (
        <Item key={index} />
      ))}
    </footer>
  )
}
