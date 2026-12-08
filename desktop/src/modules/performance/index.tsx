import { TrendingUp } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { PerformancePage } from './PerformancePage'

export const featureModule: FeatureModule = {
  id: 'performance',
  nav: { label: 'Performance', icon: TrendingUp, order: 7, shortcut: '7' },
  path: 'performance',
  page: PerformancePage,
}
