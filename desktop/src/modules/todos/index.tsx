import { ListTodo, Plus } from 'lucide-react'

import { isMac } from '@/shared/lib/platform'
import type { FeatureModule } from '@/shared/modules/types'

import { QuickAddWindow } from './QuickAddWindow'
import { TodayWidget } from './TodayWidget'
import { TodosPage } from './TodosPage'

export const featureModule: FeatureModule = {
  id: 'todos',
  nav: { label: 'Todos', icon: ListTodo, order: 2, shortcut: '2' },
  path: 'todos',
  page: TodosPage,
  windows: { 'quick-add': QuickAddWindow },
  widgets: [
    {
      id: 'todos.today',
      title: "Today's todos",
      order: 10,
      link: '/todos',
      component: TodayWidget,
    },
  ],
  quickActions: [
    {
      id: 'todos.new',
      label: 'New todo',
      icon: Plus,
      shortcut: isMac() ? '⌘⇧T' : 'Ctrl+Shift+T',
      order: 10,
      run: () => window.workAssistant?.showQuickAdd(),
    },
  ],
}
