import { Hammer } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { TasksPage } from './TasksPage'

export const featureModule: FeatureModule = {
  id: 'tasks',
  nav: { label: 'Tasks', icon: Hammer, order: 3, shortcut: '3' },
  path: 'tasks',
  page: TasksPage,
}
