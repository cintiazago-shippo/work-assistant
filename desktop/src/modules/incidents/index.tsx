import { Siren } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { IncidentsPage } from './IncidentsPage'

export const featureModule: FeatureModule = {
  id: 'incidents',
  nav: { label: 'Incidents', icon: Siren, order: 4, shortcut: '4' },
  path: 'incidents',
  page: IncidentsPage,
}
