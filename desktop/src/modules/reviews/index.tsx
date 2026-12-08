import { GitPullRequest } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function ReviewsPage() {
  return (
    <PlaceholderPage
      icon={GitPullRequest}
      title="Reviews"
      description="Your review queue with AI pre-reviews and draft comments you post when ready."
      milestone="M5"
    />
  )
}

export const reviewsModule: FeatureModule = {
  id: 'reviews',
  nav: { label: 'Reviews', icon: GitPullRequest, order: 5, shortcut: '5' },
  path: 'reviews',
  page: ReviewsPage,
}
