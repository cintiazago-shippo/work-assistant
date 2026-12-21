import { GitPullRequest } from 'lucide-react'
import { Link } from 'react-router'

import { useQueue } from './api'
import { waiting } from './format'

const SHOWN = 3

/** "Waiting for you" items (DSH-FR-02, S5.2-D3): the top 3 review requests, then "+N more". */
export function WaitingReviews() {
  const queue = useQueue()
  const items = queue.data?.items ?? []
  return (
    <>
      {items.slice(0, SHOWN).map((item) => (
        <li
          key={item.id}
          className="rounded-lg border border-sky-200 bg-sky-50/60 px-3 py-2 dark:border-sky-900 dark:bg-sky-950/30"
        >
          <a
            href={item.url}
            target="_blank"
            rel="noreferrer"
            className="group flex items-start gap-2"
          >
            <GitPullRequest className="mt-0.5 size-4 shrink-0 text-sky-600" aria-hidden />
            <span className="min-w-0">
              <span className="block font-medium group-hover:underline">Review · {item.title}</span>
              <span className="block truncate text-xs text-zinc-500">
                {item.repo} · waiting {waiting(item.waiting_hours)}
              </span>
            </span>
          </a>
        </li>
      ))}
      {items.length > SHOWN && (
        <li className="px-3 text-xs">
          <Link to="/reviews" className="text-zinc-600 hover:underline dark:text-zinc-400">
            +{items.length - SHOWN} more {items.length - SHOWN === 1 ? 'review' : 'reviews'}
          </Link>
        </li>
      )}
    </>
  )
}
