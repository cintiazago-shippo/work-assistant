import type { RunStatus } from './api'

export const STATUS: Record<RunStatus, { label: string; tone: string }> = {
  queued: {
    label: 'Queued',
    tone: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300',
  },
  running: {
    label: 'Running',
    tone: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300',
  },
  waiting_approval: {
    label: 'Waiting for you',
    tone: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  },
  paused: {
    label: 'Paused',
    tone: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  },
  succeeded: {
    label: 'Done',
    tone: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300',
  },
  failed: { label: 'Failed', tone: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300' },
  cancelled: { label: 'Cancelled', tone: 'bg-zinc-100 text-zinc-500 dark:bg-zinc-800' },
  interrupted: { label: 'Interrupted', tone: 'bg-zinc-100 text-zinc-500 dark:bg-zinc-800' },
}

export function usd(value: number): string {
  return value < 0.01 && value > 0 ? '<$0.01' : `$${value.toFixed(2)}`
}

export function since(iso: string, now: Date = new Date()): string {
  const minutes = Math.round((now.getTime() - new Date(iso).getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
