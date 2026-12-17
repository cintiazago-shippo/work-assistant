import { Moon, Sunrise, Target, TrendingUp } from 'lucide-react'

import { isMac } from '@/shared/lib/platform'
import type { FeatureModule } from '@/shared/modules/types'

import { EndDayShortcut } from './EndDayShortcut'
import { GoalsWidget } from './GoalsWidget'
import { PerformancePage } from './PerformancePage'
import { PerformanceSettings } from './PerformanceSettings'
import { useStartOfDay } from './start'
import { StartOfDay } from './StartOfDay'

export const featureModule: FeatureModule = {
  id: 'performance',
  nav: { label: 'Performance', icon: TrendingUp, order: 7, shortcut: '7' },
  path: 'performance',
  page: PerformancePage,
  widgets: [
    {
      id: 'performance.goals',
      title: "Today's goals",
      order: 30,
      link: '/performance',
      component: GoalsWidget,
    },
  ],
  quickActions: [
    {
      id: 'performance.start-day',
      label: 'Start day',
      icon: Sunrise,
      order: 10,
      run: () => useStartOfDay.getState().show(),
    },
    { id: 'performance.goal', label: 'Add goal', icon: Target, order: 20, to: '/performance' },
    {
      id: 'performance.end-day',
      label: 'End day',
      icon: Moon,
      shortcut: isMac() ? '⌘⇧E' : 'Ctrl+Shift+E',
      order: 90,
      to: '/performance/review',
    },
  ],
  overlays: [EndDayShortcut, StartOfDay],
  settingsSections: [PerformanceSettings],
}
