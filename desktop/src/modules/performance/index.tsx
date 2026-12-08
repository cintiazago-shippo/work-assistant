import { TrendingUp } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function PerformancePage() {
  return (
    <PlaceholderPage
      icon={TrendingUp}
      title="Performance"
      description="Daily review, suggestions for tomorrow, and goals for the day, week and month."
      milestone="M1/M4"
    />
  )
}

export const performanceModule: FeatureModule = {
  id: 'performance',
  nav: { label: 'Performance', icon: TrendingUp, order: 7, shortcut: '7' },
  path: 'performance',
  page: PerformancePage,
}
