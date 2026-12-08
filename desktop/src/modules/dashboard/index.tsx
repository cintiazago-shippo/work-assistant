import { LayoutDashboard } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function DashboardPage() {
  return (
    <PlaceholderPage
      icon={LayoutDashboard}
      title="Dashboard"
      description="Everything you use most in one place: today's todos, goals, active tasks, running agents, reviews and incidents."
      milestone="M1"
    />
  )
}

export const dashboardModule: FeatureModule = {
  id: 'dashboard',
  nav: { label: 'Dashboard', icon: LayoutDashboard, order: 1, shortcut: '1' },
  path: 'dashboard',
  page: DashboardPage,
}
