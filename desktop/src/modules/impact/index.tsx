import { Award } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { ImpactPage } from './ImpactPage'

export const featureModule: FeatureModule = {
  id: 'impact',
  nav: { label: 'Impact', icon: Award, order: 7.5, shortcut: '9' }, // after Performance (M3.5-D3)
  path: 'impact',
  page: ImpactPage,
}
