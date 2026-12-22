import { Link } from 'react-router'

import { useInvestigations, type Investigation } from './api'
import { SeverityChip, StatusPill } from './format'

const SHOWN = 5
const LIVE = new Set<Investigation['status']>(['open', 'investigating', 'mitigated'])
const FILTERS = { kind: null, severity: null, status: 'not_closed' } as const

/** Dashboard (S6.4, F1): investigations not resolved or closed, most severe first, then the
 * most recently changed; at most 5. */
export function IncidentsWidget() {
  const query = useInvestigations(FILTERS)
  if (query.isPending) return <p className="text-zinc-500">Loading…</p>
  if (query.isError) throw query.error // the widget frame shows an error tile
  const open = query.data.items
    .filter((x) => LIVE.has(x.status))
    .sort(
      (a, b) => a.severity.localeCompare(b.severity) || b.updated_at.localeCompare(a.updated_at),
    )
  if (open.length === 0) {
    return <p className="py-2 text-center text-zinc-500">No open investigations.</p>
  }
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-xs text-zinc-500">{open.length} open</p>
      <ul
        aria-label="Open investigations"
        className="divide-y divide-zinc-100 dark:divide-zinc-900"
      >
        {open.slice(0, SHOWN).map((x) => (
          <li key={x.id} className="py-1.5">
            <Link to={`/incidents/${x.id}`} className="group block">
              <span className="block truncate group-hover:underline">{x.title}</span>
              <span className="mt-0.5 flex items-center gap-2 text-xs text-zinc-500">
                <SeverityChip severity={x.severity} />
                <StatusPill status={x.status} />
                <span>#{x.number}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      <Link to="/incidents" className="text-xs text-zinc-600 hover:underline dark:text-zinc-400">
        All investigations
      </Link>
    </div>
  )
}
