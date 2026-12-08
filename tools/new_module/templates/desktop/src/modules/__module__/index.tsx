import { {{icon}} } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { {{Module}}Page } from './{{Module}}Page'

export const featureModule: FeatureModule = {
  id: '{{module}}',
  nav: { label: '{{label}}', icon: {{icon}}, order: {{order}}{{shortcut_field}} },
  path: '{{module}}',
  page: {{Module}}Page,
}
