import { dashboardModule } from '@/modules/dashboard'
import { incidentsModule } from '@/modules/incidents'
import { performanceModule } from '@/modules/performance'
import { reviewsModule } from '@/modules/reviews'
import { settingsModule } from '@/modules/settings'
import { studyModule } from '@/modules/study'
import { tasksModule } from '@/modules/tasks'
import { todosModule } from '@/modules/todos'
import type { FeatureModule } from '@/shared/modules/types'

/** Every feature module. Adding a section = one import + one entry here. */
const registered: FeatureModule[] = [
  dashboardModule,
  todosModule,
  tasksModule,
  incidentsModule,
  reviewsModule,
  studyModule,
  performanceModule,
  settingsModule,
]

export const modules: FeatureModule[] = [...registered].sort((a, b) => a.nav.order - b.nav.order)
