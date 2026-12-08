import { useQuery } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'

/** Query keys start with the module that emits the events (`Activity.*` → "activity"). */
const recentKey = ['activity', 'recent'] as const

export function timeAgo(iso: string, now: Date = new Date()): string {
  const minutes = Math.round((now.getTime() - new Date(iso).getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

/** Dashboard: what you did lately, from the activity log (newest first). */
export function ActivityWidget() {
  const recent = useQuery({
    queryKey: recentKey,
    queryFn: () => unwrap(api().GET('/api/v1/activity', { params: { query: { limit: 8 } } })),
  })

  if (recent.isPending) return <p className="text-zinc-500">Loading…</p>
  if (recent.isError) throw recent.error

  if (recent.data.items.length === 0) {
    return <p className="text-zinc-500">What you do shows up here: checked todos, goals reached…</p>
  }
  return (
    <ul aria-label="Recent activity" className="space-y-1.5">
      {recent.data.items.map((entry) => (
        <li key={entry.id} className="flex items-baseline gap-2">
          <span className="min-w-0 flex-1 truncate">{entry.summary}</span>
          <time dateTime={entry.occurred_at} className="shrink-0 text-xs text-zinc-500">
            {timeAgo(entry.occurred_at)}
          </time>
        </li>
      ))}
    </ul>
  )
}
