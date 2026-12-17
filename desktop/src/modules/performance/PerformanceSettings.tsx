import { useState } from 'react'

import {
  DEFAULT_REMINDER,
  describeNext,
  type ReminderChoice,
  type ReminderView,
  useReminder,
  useSetReminder,
} from './reminder'
import { ReminderFields } from './ReminderFields'

/** Settings → Performance: the reminder to close the day, saved as I change it (S4.5). */
export function PerformanceSettings() {
  const reminder = useReminder()
  return (
    <section aria-labelledby="settings-performance">
      <h2 id="settings-performance" className="mb-2 text-sm font-semibold">
        Performance
      </h2>
      <div className="space-y-2 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
        <h3 className="text-[13px] font-medium">Remind me to close the day</h3>
        {reminder.isPending && <p className="text-[13px] text-zinc-500">Loading…</p>}
        {reminder.isError && (
          <p role="alert" className="text-[13px] text-red-600">
            Couldn&apos;t load the reminder.
          </p>
        )}
        {reminder.data && <ReminderForm initial={reminder.data} />}
      </div>
    </section>
  )
}

function ReminderForm({ initial }: { initial: ReminderView }) {
  const save = useSetReminder()
  const [value, setValue] = useState<Required<ReminderChoice>>(() =>
    initial.answered
      ? { enabled: initial.enabled, at: initial.at, weekdays: initial.weekdays }
      : { ...DEFAULT_REMINDER, enabled: false },
  )
  const change = (next: Required<ReminderChoice>) => {
    setValue(next)
    if (next.enabled && next.weekdays.length === 0) return // pick a day first
    save.mutate(next)
  }
  const view = save.data ?? initial
  const status =
    value.enabled && value.weekdays.length === 0
      ? 'Pick at least one day.'
      : save.isError
        ? "Couldn't save the reminder."
        : `${describeNext(view)}${view.today_closed && view.enabled ? ' · today is closed' : ''}. Clicking the notification opens today's Daily review.`
  return (
    <>
      <ReminderFields value={value} onChange={change} />
      <p className="text-xs text-zinc-500" role="status">
        {status}
      </p>
    </>
  )
}
