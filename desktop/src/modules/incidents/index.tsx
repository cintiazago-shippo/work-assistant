import { Siren } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { IncidentsPage } from './IncidentsPage'
import { IncidentsWidget } from './IncidentsWidget'
import { WaitingInvestigations } from './WaitingInvestigations'

export const featureModule: FeatureModule = {
  id: 'incidents',
  nav: { label: 'Incidents', icon: Siren, order: 4, shortcut: '4' },
  path: 'incidents',
  page: IncidentsPage,
  widgets: [
    {
      id: 'incidents.open',
      title: 'Incidents',
      order: 25,
      link: '/incidents',
      component: IncidentsWidget,
    },
  ],
  waitingItems: [WaitingInvestigations],
}
