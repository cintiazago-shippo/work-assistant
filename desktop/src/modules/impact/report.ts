import type { ReportDelivery } from './api'
import { duration } from './periods'
import { weight } from './RatingChip'

/** Highlights (IMP-FR-14, M3.5-D21): pinned first, then hardest, then newest; top 5. */
export const HIGHLIGHTS = 5

export function highlights(
  deliveries: ReportDelivery[],
  { all = false, hidden = false }: { all?: boolean; hidden?: boolean } = {},
): ReportDelivery[] {
  const shown = deliveries.filter((d) => hidden || !d.hidden)
  const sorted = [...shown].sort(
    (a, b) =>
      Number(b.pinned) - Number(a.pinned) ||
      weight(b.rating.level) - weight(a.rating.level) ||
      b.done_at.localeCompare(a.done_at),
  )
  return all ? sorted : sorted.slice(0, HIGHLIGHTS)
}

/** Every delivery in level order, hardest first; unrated last (IMP-FR-16). */
export function byComplexity(deliveries: ReportDelivery[]): ReportDelivery[] {
  return [...deliveries].sort(
    (a, b) => weight(b.rating.level) - weight(a.rating.level) || b.done_at.localeCompare(a.done_at),
  )
}

const repoName = (repo: string) => repo.split('/')[1] ?? repo

/** "CET-102 · 3 PRs in rating, rateService" / "goshippo/rating #233". */
export function linksLine(d: ReportDelivery): string {
  if (d.kind === 'pr') return d.ref.replace('#', ' #')
  const prs = d.prs.length
  const where = d.repos.map(repoName).join(', ')
  return [d.ref, prs ? `${prs} PR${prs > 1 ? 's' : ''} in ${where}` : 'no PRs'].join(' · ')
}

/** "+1,240 −380 · 46 files · 3 repos · stacked · 6d · 2 review rounds". */
export function signalsLine(d: ReportDelivery): string {
  if (d.kind === 'ticket' && d.prs.length === 0) return 'No PRs linked'
  const parts = [
    `+${d.additions.toLocaleString('en-US')} −${d.deletions.toLocaleString('en-US')}`,
    `${d.files} file${d.files === 1 ? '' : 's'}`,
  ]
  if (d.repos.length > 1) parts.push(`${d.repos.length} repos`)
  if (d.stacked) parts.push('stacked')
  if (d.cycle_time_s !== null) parts.push(duration(d.cycle_time_s))
  parts.push(`${d.review_rounds} review round${d.review_rounds === 1 ? '' : 's'}`)
  return parts.join(' · ')
}

export const shortDate = (iso: string) =>
  new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })

/** "▲ 36% vs 50" / "same as before (50)". */
export function change(
  now: number,
  before: number | null | undefined,
): {
  text: string
  tone: 'up' | 'down' | 'flat'
} | null {
  if (before === null || before === undefined) return null
  if (now === before) return { text: `same as before (${before})`, tone: 'flat' }
  const pct = before === 0 ? null : Math.round((Math.abs(now - before) / before) * 100)
  const arrow = now > before ? '▲' : '▼'
  return {
    text: pct === null ? `${arrow} from ${before}` : `${arrow} ${pct}% vs ${before}`,
    tone: now > before ? 'up' : 'down',
  }
}
