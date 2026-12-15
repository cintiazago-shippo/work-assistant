import { Hammer, Plus } from 'lucide-react'

import { isMac } from '@/shared/lib/platform'
import type { FeatureModule } from '@/shared/modules/types'

import { ActiveTasksWidget } from './ActiveTasksWidget'
import { NewTaskDialog } from './NewTaskDialog'
import { useNewTask } from './newTask'
import { TasksPage } from './TasksPage'
import { WaitingPlans } from './WaitingPlans'

export const featureModule: FeatureModule = {
  id: 'tasks',
  nav: { label: 'Tasks', icon: Hammer, order: 3, shortcut: '3' },
  path: 'tasks',
  page: TasksPage,
  widgets: [
    {
      id: 'tasks.active',
      title: 'Active tasks',
      order: 20,
      link: '/tasks',
      component: ActiveTasksWidget,
    },
  ],
  quickActions: [
    {
      id: 'tasks.new',
      label: 'New task',
      icon: Plus,
      shortcut: isMac() ? '⌘N' : 'Ctrl+N',
      order: 20,
      run: () => useNewTask.getState().show(),
    },
  ],
  overlays: [NewTaskDialog],
  waitingItems: [WaitingPlans],
}
