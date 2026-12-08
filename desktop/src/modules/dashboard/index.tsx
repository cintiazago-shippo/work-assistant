import { LayoutDashboard } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { ActivityWidget } from './ActivityWidget'
import { DashboardPage } from './DashboardPage'

/**
 * Dashboard (F1): a read-only composition of the widgets other modules contribute. It has
 * no backend in M1 (M1-D2); it owns only the "Recent activity" widget.
 */
export const featureModule: FeatureModule = {
  id: 'dashboard',
  nav: { label: 'Dashboard', icon: LayoutDashboard, order: 1, shortcut: '1' },
  path: 'dashboard',
  page: DashboardPage,
  widgets: [
    {
      id: 'dashboard.activity',
      title: 'Recent activity',
      order: 40,
      component: ActivityWidget,
    },
  ],
}
