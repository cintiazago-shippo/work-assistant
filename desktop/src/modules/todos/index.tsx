import { ListTodo } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function TodosPage() {
  return (
    <PlaceholderPage
      icon={ListTodo}
      title="Todos"
      description="A fast list of what to do today. Quick add, check off, reorder."
      milestone="M1"
    />
  )
}

export const todosModule: FeatureModule = {
  id: 'todos',
  nav: { label: 'Todos', icon: ListTodo, order: 2, shortcut: '2' },
  path: 'todos',
  page: TodosPage,
}
