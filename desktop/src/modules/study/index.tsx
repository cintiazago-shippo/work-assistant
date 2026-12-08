import { BookOpen } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function StudyPage() {
  return (
    <PlaceholderPage
      icon={BookOpen}
      title="Study"
      description="Research a subject with agents and get summaries of the best articles, posts and books."
      milestone="M7"
    />
  )
}

export const studyModule: FeatureModule = {
  id: 'study',
  nav: { label: 'Study', icon: BookOpen, order: 6, shortcut: '6' },
  path: 'study',
  page: StudyPage,
}
