import { cn } from '@/shared/ui/cn'

import type { ReminderChoice } from './reminder'

const DAYS = [
  ['M', 'Monday'],
  ['T', 'Tuesday'],
  ['W', 'Wednesday'],
  ['T', 'Thursday'],
  ['F', 'Friday'],
  ['S', 'Saturday'],
  ['S', 'Sunday'],
] as const

/** Time, seven day toggles and *No reminder*: the panel step and Settings (S4.5). */
export function ReminderFields({
  value,
  onChange,
}: {
  value: Required<ReminderChoice>
  onChange: (value: Required<ReminderChoice>) => void
}) {
  const at = value.at.slice(0, 5)
  return (
    <div className="flex flex-wrap items-center gap-2 text-[13px]">
      <label className={cn('flex items-center gap-1.5', !value.enabled && 'text-zinc-400')}>
        At
        <input
          type="time"
          aria-label="Reminder time"
          value={at}
          disabled={!value.enabled}
          onChange={(e) => e.target.value && onChange({ ...value, at: e.target.value })}
          className="h-8 rounded-md border border-zinc-300 px-1.5 dark:border-zinc-700 dark:bg-zinc-900"
        />
      </label>
      <span className={cn(!value.enabled && 'text-zinc-400')}>on</span>
      <div role="group" aria-label="Days" className="flex gap-1">
        {DAYS.map(([letter, name], day) => {
          const on = value.weekdays.includes(day)
          return (
            <button
              key={name}
              type="button"
              aria-label={name}
              aria-pressed={on}
              disabled={!value.enabled}
              onClick={() =>
                onChange({
                  ...value,
                  weekdays: on
                    ? value.weekdays.filter((d) => d !== day)
                    : [...value.weekdays, day].sort((a, b) => a - b),
                })
              }
              className={cn(
                'size-7 rounded-md border text-xs font-medium disabled:opacity-40',
                on
                  ? 'border-indigo-600 bg-indigo-600 text-white'
                  : 'border-zinc-300 text-zinc-600 dark:border-zinc-700 dark:text-zinc-300',
              )}
            >
              {letter}
            </button>
          )
        })}
      </div>
      <label className="ml-auto flex items-center gap-1.5 text-zinc-600 dark:text-zinc-400">
        <input
          type="checkbox"
          checked={!value.enabled}
          onChange={(e) => onChange({ ...value, enabled: !e.target.checked })}
          className="size-4 accent-indigo-600"
        />
        No reminder
      </label>
    </div>
  )
}
