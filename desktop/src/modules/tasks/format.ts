import type { OutcomeKind, StepRun, StepStatus, Task, TaskStatus } from './api'

/** Board columns, in order (F3 lifecycle). Cancelled is only in the list. */
export const BOARD: TaskStatus[] = ['backlog', 'planning', 'in_progress', 'in_review', 'done']
export const ALL_STATUSES: TaskStatus[] = [...BOARD, 'cancelled']
export const ACTIVE: TaskStatus[] = ['planning', 'in_progress', 'in_review']

export const STATUS: Record<TaskStatus, { label: string; dot: string; badge: string }> = {
  backlog: {
    label: 'Backlog',
    dot: 'bg-zinc-400',
    badge: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
  },
  planning: {
    label: 'Planning',
    dot: 'bg-violet-500',
    badge: 'bg-violet-50 text-violet-700 dark:bg-violet-950 dark:text-violet-300',
  },
  in_progress: {
    label: 'In progress',
    dot: 'bg-indigo-500',
    badge: 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300',
  },
  in_review: {
    label: 'In review',
    dot: 'bg-amber-500',
    badge: 'bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  },
  done: {
    label: 'Done',
    dot: 'bg-emerald-500',
    badge: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300',
  },
  cancelled: {
    label: 'Cancelled',
    dot: 'bg-zinc-300',
    badge: 'bg-zinc-100 text-zinc-500 line-through dark:bg-zinc-800 dark:text-zinc-400',
  },
}

export const OUTCOME_KINDS: { id: OutcomeKind; label: string }[] = [
  { id: 'pull_request', label: 'Pull request' },
  { id: 'document', label: 'Document' },
  { id: 'commit', label: 'Commit' },
  { id: 'summary', label: 'Summary' },
  { id: 'report', label: 'Report' },
  { id: 'comment', label: 'Comment' },
  { id: 'other', label: 'Other' },
]

/** `CET-88`, `cet-88`, ` CET-88 ` look like Jira keys; anything else is a title. */
export function isJiraKey(text: string): boolean {
  return /^[A-Za-z][A-Za-z0-9]+-\d+$/.test(text.trim())
}

export function ago(iso: string, now: Date = new Date()): string {
  const minutes = Math.max(0, Math.round((now.getTime() - new Date(iso).getTime()) / 60_000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days} d ago`
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`
}

/** The card's footer: what's going on with the task now (more lines arrive in S3.5–S3.7). */
export function statusLine(task: Task, now: Date = new Date()): { text: string; tone: Tone } {
  if (task.planner_run_id) return { text: 'Planner running', tone: 'active' }
  const open = task.status !== 'done' && task.status !== 'cancelled'
  if (open && task.plan && !task.plan.approved_at) {
    return { text: 'Plan ready: approve', tone: 'attention' }
  }
  if (task.done_suggested) return { text: 'All PRs merged — mark done?', tone: 'attention' }
  const steps = stepLine(task)
  if (steps) return steps
  if (task.active_run_ids.length > 0) {
    const n = task.active_run_ids.length
    return { text: n === 1 ? 'Agent running' : `${n} agents running`, tone: 'active' }
  }
  if (task.status === 'done' || task.status === 'cancelled') {
    return { text: `${STATUS[task.status].label} · ${ago(task.updated_at, now)}`, tone: 'muted' }
  }
  if (task.repos.length === 0 && task.status !== 'in_review') {
    return { text: 'No repo yet: pick one', tone: 'muted' }
  }
  if (task.outcomes.length > 0) {
    return { text: plural(task.outcomes.length, 'outcome'), tone: 'muted' }
  }
  if (task.plan?.approved_at && task.status === 'planning') {
    return { text: 'Plan approved', tone: 'muted' }
  }
  const origin = task.jira ? 'Imported from Jira' : 'Created'
  return { text: `${origin} · ${ago(task.created_at, now)}`, tone: 'muted' }
}

/** "Step 2 of 3 · running" (S3.5): the step being worked on, or the latest one. */
function stepLine(task: Task): { text: string; tone: Tone } | null {
  const total = task.plan?.steps.length ?? 0
  if (task.steps.length === 0 || total === 0) return null
  const current =
    task.steps.find((s) => s.status === 'waiting') ??
    task.steps.find((s) => s.status === 'running') ??
    task.steps.at(-1)
  if (!current) return null
  const where = `Step ${current.n} of ${total}`
  const failing = task.steps.find((s) => s.pr?.sync?.ci === 'failing' && s.pr.sync.state === 'open')
  if (failing && current.status !== 'waiting' && current.status !== 'running') {
    return { text: `Step ${failing.n} of ${total} · CI failing`, tone: 'attention' }
  }
  const ready = prReady(task)[0]
  if (ready && current.status !== 'waiting') {
    return { text: `Step ${ready.n} of ${total} · PR ready`, tone: 'attention' }
  }
  if (current.status === 'waiting') return { text: `${where} · waiting for you`, tone: 'attention' }
  if (current.status === 'running') return { text: `${where} · running`, tone: 'active' }
  if (current.status === 'failed') return { text: `${where} · failed`, tone: 'attention' }
  const done = task.steps.filter((s) => s.status === 'done').length
  if (done === total) return { text: `All ${total} steps done`, tone: 'muted' }
  return { text: `${where} · ${STEP_STATUS[current.status].label.toLowerCase()}`, tone: 'muted' }
}

/** Done steps whose draft PR card waits for me (S3.6). */
export function prReady(task: Task): StepRun[] {
  if (task.status === 'done' || task.status === 'cancelled') return []
  return task.steps.filter(
    (s) => s.status === 'done' && (s.pr?.status === 'proposed' || s.pr?.status === 'failed'),
  )
}

export const STEP_STATUS: Record<StepStatus, { label: string; badge: string }> = {
  not_started: {
    label: 'Not started',
    badge: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400',
  },
  queued: {
    label: 'Queued',
    badge: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400',
  },
  running: {
    label: 'Running',
    badge: 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300',
  },
  waiting: {
    label: 'Waiting for you',
    badge: 'bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  },
  done: {
    label: 'Done',
    badge: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300',
  },
  failed: { label: 'Failed', badge: 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300' },
  cancelled: {
    label: 'Cancelled',
    badge: 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400',
  },
}

/** "12 min", "1 h 05 min": how long a step has run. */
export function duration(fromIso: string, toIso: string | null, now: Date = new Date()): string {
  const end = toIso ? new Date(toIso) : now
  const minutes = Math.max(0, Math.round((end.getTime() - new Date(fromIso).getTime()) / 60_000))
  if (minutes < 1) return '< 1 min'
  if (minutes < 60) return `${minutes} min`
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')} min`
}

export type Tone = 'active' | 'attention' | 'muted'

export const TONE: Record<Tone, string> = {
  active: 'text-indigo-600 dark:text-indigo-400',
  attention: 'font-medium text-amber-700 dark:text-amber-400',
  muted: 'text-zinc-500',
}

export function matches(task: Task, search: string, repo: string | null): boolean {
  if (repo && !task.repos.some((r) => r.path === repo)) return false
  const text = search.trim().toLowerCase()
  if (!text) return true
  return task.title.toLowerCase().includes(text) || !!task.jira?.key.toLowerCase().includes(text)
}

/** Repos the tasks use, by name, for the *All repos* filter. */
export function reposOf(tasks: Task[]): { path: string; name: string }[] {
  const byPath = new Map<string, string>()
  for (const t of tasks) for (const r of t.repos) byPath.set(r.path, r.name)
  return [...byPath]
    .map(([path, name]) => ({ path, name }))
    .sort((a, b) => a.name.localeCompare(b.name))
}

export function byUpdated(a: Task, b: Task): number {
  return b.updated_at.localeCompare(a.updated_at)
}
