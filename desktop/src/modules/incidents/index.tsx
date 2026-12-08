import { Siren } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'
import { PlaceholderPage } from '@/shared/ui/PlaceholderPage'

function IncidentsPage() {
  return (
    <PlaceholderPage
      icon={Siren}
      title="Incidents"
      description="Analyze bugs and incidents: collect signals, let agents form hypotheses, find the root cause."
      milestone="M6"
    />
  )
}

export const incidentsModule: FeatureModule = {
  id: 'incidents',
  nav: { label: 'Incidents', icon: Siren, order: 4, shortcut: '4' },
  path: 'incidents',
  page: IncidentsPage,
}
