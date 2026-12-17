import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'

import { type HistoryRow, useHistory } from './days'
import { dayShort, localToday, monthTitle, shiftMonth } from './format'

const STATUS: Record<string, { label: string; className: string }> = {
  open: {
    label: 'Open',
    className: 'bg-orange-50 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
  },
  closed: {
    label: 'Closed',
    className: 'bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-300',
  },
  skipped: {
    label: 'Skipped',
    className: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
  },
}

const th =
  'border-b border-zinc-200 bg-zinc-50 px-3 py-2 text-left text-[11px] font-semibold tracking-wide text-zinc-500 uppercase dark:border-zinc-800 dark:bg-zinc-900'
const td = 'border-b border-zinc-100 px-3 py-2.5 align-top dark:border-zinc-800'

function delivered(row: HistoryRow): string {
  const parts = [
    row.prs_merged !== null &&
      row.prs_merged > 0 &&
      `${row.prs_merged} PR${row.prs_merged === 1 ? '' : 's'}`,
    row.reviews !== null &&
      row.reviews > 0 &&
      `${row.reviews} review${row.reviews === 1 ? '' : 's'}`,
  ].filter(Boolean)
  return parts.length ? parts.join(' · ') : '—'
}

/** History by day (PRF-FR-15, S4.2): one row per recorded day of the month. */
export function History() {
  const thisMonth = localToday().slice(0, 7)
  const [month, setMonth] = useState(thisMonth)
  const history = useHistory(month)

  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <div className="flex items-center gap-2">
        <h2 className="text-base font-semibold">{monthTitle(month)}</h2>
        <span className="ml-auto flex items-center gap-1">
          <Button
            variant="ghost"
            className="h-7 px-1.5"
            aria-label="Previous month"
            onClick={() => setMonth(shiftMonth(month, -1))}
          >
            <ChevronLeft className="size-4" aria-hidden />
          </Button>
          <Button
            variant="ghost"
            className="h-7 px-1.5"
            aria-label="Next month"
            disabled={month === thisMonth}
            onClick={() => setMonth(shiftMonth(month, 1))}
          >
            <ChevronRight className="size-4" aria-hidden />
          </Button>
        </span>
      </div>

      {history.isPending && <p className="text-zinc-500">Loading…</p>}
      {history.isError && (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Could not load the history: {history.error.message}
        </p>
      )}
      {history.isSuccess && history.data.rows.length === 0 && (
        <p className="rounded-lg bg-zinc-50 px-3 py-2 text-[13px] text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
          No days recorded this month. A day appears once the app is open that day.
        </p>
      )}
      {history.isSuccess && history.data.rows.length > 0 && (
        <>
          <p className="flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-zinc-700 dark:text-zinc-300">
            <span>
              <b>{history.data.days_closed}</b> day{history.data.days_closed === 1 ? '' : 's'}{' '}
              closed
            </span>
            <span>
              <b>{history.data.days_skipped}</b> skipped
            </span>
            {history.data.planned_done_pct !== null && (
              <span>
                <b>{history.data.planned_done_pct}%</b> of planned todos done
              </span>
            )}
            {history.data.energy_avg !== null && (
              <span>
                energy avg <b>{history.data.energy_avg}</b>
              </span>
            )}
          </p>
          <table className="w-full border-separate border-spacing-0 overflow-clip rounded-lg border border-zinc-200 text-[13px] dark:border-zinc-800">
            <thead>
              <tr>
                <th scope="col" className={th} style={{ width: '18%' }}>
                  Day
                </th>
                <th scope="col" className={th} style={{ width: '12%' }}>
                  Status
                </th>
                <th scope="col" className={th} style={{ width: '15%' }}>
                  Todos
                </th>
                <th scope="col" className={th} style={{ width: '15%' }}>
                  Delivered
                </th>
                <th scope="col" className={th} style={{ width: '12%' }}>
                  Suggestions
                </th>
                <th scope="col" className={th} style={{ width: '9%' }}>
                  Energy
                </th>
                <th scope="col" className={th} style={{ width: '19%' }}>
                  Went well
                </th>
              </tr>
            </thead>
            <tbody>
              {history.data.rows.map((row) => {
                const status = STATUS[row.status] ?? STATUS['skipped']
                const to =
                  row.date === localToday()
                    ? '/performance/review'
                    : `/performance/review/${row.date}`
                return (
                  <tr key={row.date}>
                    <th scope="row" className={cn(td, 'text-left font-medium')}>
                      <Link to={to} className="hover:underline">
                        {dayShort(row.date)}
                      </Link>
                    </th>
                    <td className={td}>
                      <span
                        className={cn(
                          'rounded-full px-2 py-0.5 text-xs font-medium',
                          status?.className,
                        )}
                      >
                        {status?.label}
                      </span>
                    </td>
                    <td className={td}>
                      {row.todos_done_of_planned} of {row.todos_planned}
                      {row.todos_added > 0 && ` · +${row.todos_added}`}
                    </td>
                    <td className={td}>
                      {delivered(row)}
                      {row.after_close > 0 && (
                        <div className="text-xs text-zinc-500">
                          +{row.after_close} after closing
                        </div>
                      )}
                    </td>
                    <td className={td}>
                      {row.suggestions_shown
                        ? `${row.suggestions_added} of ${row.suggestions_shown} added`
                        : '—'}
                    </td>
                    <td className={td}>{row.energy ?? '—'}</td>
                    <td className={cn(td, 'text-zinc-600 dark:text-zinc-400')}>
                      {row.went_well || '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}
