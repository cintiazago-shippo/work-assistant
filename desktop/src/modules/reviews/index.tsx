import { ArrowRight, GitPullRequest } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { ReviewNextButton } from './ReviewNextButton'
import { ReviewQueueWidget } from './ReviewQueueWidget'
import { ReviewsPage } from './ReviewsPage'
import { WaitingReviews } from './WaitingReviews'

export const featureModule: FeatureModule = {
  id: 'reviews',
  nav: { label: 'Reviews', icon: GitPullRequest, order: 5, shortcut: '5' },
  path: 'reviews',
  page: ReviewsPage,
  widgets: [
    {
      id: 'reviews.queue',
      title: 'Review queue',
      order: 30,
      link: '/reviews',
      component: ReviewQueueWidget,
    },
  ],
  quickActions: [
    // No shortcut (S5.2-D1); the module renders it so it can be disabled when nothing waits.
    {
      id: 'reviews.next',
      label: 'Review next PR',
      icon: ArrowRight,
      order: 40,
      component: ReviewNextButton,
    },
  ],
  waitingItems: [WaitingReviews],
}
