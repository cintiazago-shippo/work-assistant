import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/shared/api/client'
import type { components } from '@/shared/api/schema'

export type ReminderView = components['schemas']['ReminderResponse']
export type ReminderChoice = components['schemas']['ReminderRequest']

export const DEFAULT_REMINDER = { enabled: true, at: '18:00', weekdays: [0, 1, 2, 3, 4] }

export const reminderKeys = { reminder: ['performance', 'reminder'] as const }

/** The reminder to close the day (PRF-FR-10, S4.5). */
export function useReminder() {
  return useQuery({
    queryKey: reminderKeys.reminder,
    queryFn: () => unwrap(api().GET('/api/v1/performance/reminder')),
  })
}

export function useSetReminder() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: ReminderChoice) =>
      unwrap(api().PUT('/api/v1/performance/reminder', { body })),
    onSuccess: (view) => {
      queryClient.setQueryData(reminderKeys.reminder, view)
      window.workAssistant?.reportChange('performance') // the main process looks again
    },
  })
}

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

/** "18:00 on weekdays", "17:30 on Mon, Wed". */
export function describeReminder(at: string, weekdays: number[]): string {
  const days = [...weekdays].sort((a, b) => a - b)
  const key = days.join(',')
  const when =
    key === '0,1,2,3,4,5,6'
      ? 'every day'
      : key === '0,1,2,3,4'
        ? 'on weekdays'
        : key === '5,6'
          ? 'on weekends'
          : `on ${days.map((d) => DAY_NAMES[d]).join(', ')}`
  return `${at.slice(0, 5)} ${when}`
}

/** "Next: today at 18:00", "Next: Monday at 18:00", "Due now". */
export function describeNext(view: ReminderView, now: Date = new Date()): string {
  if (!view.enabled) return 'No reminder'
  if (view.next_at === null) return 'No reminder this week'
  const next = new Date(view.next_at)
  if (next.getTime() <= now.getTime()) return 'Due now'
  const time = next.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  const sameDay = next.toDateString() === now.toDateString()
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
  const day = sameDay
    ? 'today'
    : next.toDateString() === tomorrow.toDateString()
      ? 'tomorrow'
      : next.toLocaleDateString('en-US', { weekday: 'long' })
  return `Next: ${day} at ${time}`
}
