import { Hammer } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function TasksPage() {
  return (
    <PlaceholderPage
      icon={Hammer}
      title="Tasks"
      description="Take a Jira ticket to a merged PR with agents: plan, implement, follow progress and outcomes."
      milestone="M3"
    />
  )
}

export const tasksModule: FeatureModule = {
  id: 'tasks',
  nav: { label: 'Tasks', icon: Hammer, order: 3, shortcut: '3' },
  path: 'tasks',
  page: TasksPage,
}
