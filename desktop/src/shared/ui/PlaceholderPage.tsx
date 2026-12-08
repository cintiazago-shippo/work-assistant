import type { LucideIcon } from 'lucide-react'

import { EmptyState } from './EmptyState'

/** Temporary page for sections whose module is not built yet (see specs/12-roadmap.md). */
export function PlaceholderPage({
  icon,
  title,
  description,
  milestone,
}: {
  icon: LucideIcon
  title: string
  description: string
  milestone: string
}) {
  return (
    <EmptyState icon={icon} title={title}>
      {description} <span className="block pt-2 text-xs">Arrives in {milestone}.</span>
    </EmptyState>
  )
}
