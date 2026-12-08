import { ListTodo } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { QuickAddWindow } from './QuickAddWindow'
import { TodosPage } from './TodosPage'

export const featureModule: FeatureModule = {
  id: 'todos',
  nav: { label: 'Todos', icon: ListTodo, order: 2, shortcut: '2' },
  path: 'todos',
  page: TodosPage,
  windows: { 'quick-add': QuickAddWindow },
}
