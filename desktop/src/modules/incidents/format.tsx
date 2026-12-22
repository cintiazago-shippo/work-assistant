import { cn } from '@/shared/ui/cn'

import type { Kind, Severity, Source, Status } from './api'

export const SEVERITIES: Severity[] = ['SEV1', 'SEV2', 'SEV3', 'SEV4']
export const KIND_LABEL: Record<Kind, string> = { incident: 'Incident', bug: 'Bug' }
export const SYSTEM_LABEL: Record<Source['system'], string> = {
  jira: 'Jira',
  newrelic: 'New Relic',
  incidentio: 'incident.io',
  slack: 'Slack',
}
export const STATUS_LABEL: Record<Status, string> = {
  open: 'Open',
  investigating: 'Investigating',
  mitigated: 'Mitigated',
  resolved: 'Resolved',
  closed: 'Closed',
}
const STATUS_TONE: Record<Status, string> = {
  open: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
  investigating: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
  mitigated: 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
  resolved: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300',
  closed: 'bg-zinc-100 text-zinc-500 dark:bg-zinc-800 dark:text-zinc-400',
}

export function SeverityChip({ severity }: { severity: Severity }) {
  const high = severity === 'SEV1' || severity === 'SEV2'
  return (
    <span
      className={cn(
        'shrink-0 rounded-md px-2 py-0.5 text-xs font-bold whitespace-nowrap',
        high
          ? 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300'
          : 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
      )}
    >
      {severity.replace('SEV', 'SEV-')}
    </span>
  )
}

export function StatusPill({ status }: { status: Status }) {
  return (
    <span
      className={cn(
        'shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap',
        STATUS_TONE[status],
      )}
    >
      {STATUS_LABEL[status]}
    </span>
  )
}
