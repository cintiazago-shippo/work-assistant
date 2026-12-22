import { Siren } from 'lucide-react'
import { Link } from 'react-router'

import { useWaitingInvestigations } from './api'

const SHOWN = 3

/** "Waiting for you" (S6.4, F1): *Investigation ready* — the investigator finished and its
 * hypotheses wait for review. */
export function WaitingInvestigations() {
  const query = useWaitingInvestigations()
  const items = query.data?.items ?? []
  return (
    <>
      {items.slice(0, SHOWN).map((item) => (
        <li
          key={item.id}
          className="rounded-lg border border-orange-200 bg-orange-50/60 px-3 py-2 dark:border-orange-900 dark:bg-orange-950/30"
        >
          <Link to={`/incidents/${item.id}`} className="group flex items-start gap-2">
            <Siren className="mt-0.5 size-4 shrink-0 text-orange-600" aria-hidden />
            <span className="min-w-0">
              <span className="block font-medium group-hover:underline">Investigation ready</span>
              <span className="block truncate text-xs text-zinc-500">
                {item.title} · {item.hypotheses}{' '}
                {item.hypotheses === 1 ? 'hypothesis' : 'hypotheses'} to review
              </span>
            </span>
          </Link>
        </li>
      ))}
      {items.length > SHOWN && (
        <li className="px-3 text-xs">
          <Link to="/incidents" className="text-zinc-600 hover:underline dark:text-zinc-400">
            +{items.length - SHOWN} more ready
          </Link>
        </li>
      )}
    </>
  )
}
