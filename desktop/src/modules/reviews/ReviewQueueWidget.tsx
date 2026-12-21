import { Link } from 'react-router'

import { cn } from '@/shared/ui/cn'

import { useQueue } from './api'
import { CI, requestedFrom, size, waiting } from './format'

const SHOWN = 5

/** Dashboard: the top of my review queue (F1, F4). */
export function ReviewQueueWidget() {
  const queue = useQueue()
  if (queue.isPending) return <p className="text-zinc-500">Loading…</p>
  if (queue.isError) throw queue.error // the widget frame shows an error tile
  const items = queue.data.items
  if (items.length === 0) {
    return <p className="py-2 text-center text-zinc-500">Nothing waiting on your review.</p>
  }
  return (
    <ul aria-label="Review queue" className="divide-y divide-zinc-100 dark:divide-zinc-900">
      {items.slice(0, SHOWN).map((item) => (
        <li key={item.id} className="py-1.5">
          <Link to={`/reviews/${item.id}`} className="group block">
            <span className="block truncate group-hover:underline">{item.title}</span>
            <span className="flex flex-wrap items-center gap-x-2 text-xs text-zinc-500">
              <span className="font-mono">{item.repo}</span>
              <span>{waiting(item.waiting_hours)}</span>
              <span className="font-mono">{size(item)}</span>
              <span className={cn(!item.to_me && 'text-zinc-400')}>{requestedFrom(item)}</span>
              <span
                className={cn(
                  'rounded-full px-1.5 text-[11px] font-semibold',
                  CI[item.ci]?.className,
                )}
              >
                {CI[item.ci]?.label}
              </span>
            </span>
          </Link>
        </li>
      ))}
      {items.length > SHOWN && (
        <li className="pt-1.5 text-xs text-zinc-500">+{items.length - SHOWN} more</li>
      )}
    </ul>
  )
}
