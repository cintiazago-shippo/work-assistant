import { Bot } from 'lucide-react'

import type { FeatureModule } from '@/shared/modules/types'

import { AgentsPage } from './AgentsPage'
import { AgentsStatus } from './AgentsStatus'
import { WaitingWidget } from './WaitingWidget'

/** Agents (specs/04): runs, live logs and approvals. The backend is a platform context. */
export const featureModule: FeatureModule = {
  id: 'agents',
  nav: { label: 'Agents', icon: Bot, order: 8, shortcut: '8' },
  path: 'agents',
  page: AgentsPage,
  statusItems: [AgentsStatus],
  widgets: [
    { id: 'agents.waiting', title: 'Waiting for you', order: 5, span: 2, component: WaitingWidget },
  ],
  quickActions: [
    { id: 'agents.new', label: 'New agent run', icon: Bot, order: 30, to: '/agents?new' },
  ],
}
