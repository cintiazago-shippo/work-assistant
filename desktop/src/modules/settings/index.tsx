import { Settings } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { SettingsPage } from './SettingsPage'

export const featureModule: FeatureModule = {
  id: 'settings',
  nav: { label: 'Settings', icon: Settings, order: 100, shortcut: ',', bottom: true },
  path: 'settings',
  page: SettingsPage,
}
