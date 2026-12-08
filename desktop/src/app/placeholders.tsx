import {
  BookOpen,
  GitPullRequest,
  Hammer,
  LayoutDashboard,
  ListTodo,
  type LucideIcon,
  Siren,
  TrendingUp,
} from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

import sections from './sections.json'

/** Planned sections (navigation metadata). `make new-module` reads it for defaults. */
export interface Section {
  id: string
  label: string
  icon: string
  order: number
  shortcut?: string
  description: string
  milestone: string
}

const ICONS: Record<string, LucideIcon> = {
  BookOpen,
  GitPullRequest,
  Hammer,
  LayoutDashboard,
  ListTodo,
  Siren,
  TrendingUp,
}

/** A section that has no module yet: shown in the nav with a "coming in Mx" page. */
export function placeholderModule(section: Section): FeatureModule {
  const icon = ICONS[section.icon] ?? LayoutDashboard
  function Page() {
    return (
      <PlaceholderPage
        icon={icon}
        title={section.label}
        description={section.description}
        milestone={section.milestone}
      />
    )
  }
  return {
    id: section.id,
    nav: {
      label: section.label,
      icon,
      order: section.order,
      ...(section.shortcut ? { shortcut: section.shortcut } : {}),
    },
    path: section.id,
    page: Page,
  }
}

export const plannedSections: Section[] = sections
