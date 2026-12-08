import { Settings, Star } from 'lucide-react'
import { describe, expect, it } from 'vitest'

import type { FeatureModule } from '@/shared/modules/types'

import { buildRegistry, modules } from './modules'

const page = () => null

describe('module registry', () => {
  it('discovers implemented modules and fills the rest with planned placeholders', () => {
    expect(modules.map((m) => m.id)).toEqual([
      'dashboard',
      'todos',
      'tasks',
      'incidents',
      'reviews',
      'study',
      'performance',
      'settings',
    ])
  })

  it('an implemented module replaces its placeholder', () => {
    const todos: FeatureModule = {
      id: 'todos',
      nav: { label: 'My todos', icon: Star, order: 2, shortcut: '2' },
      path: 'todos',
      page,
    }
    const settings: FeatureModule = {
      id: 'settings',
      nav: { label: 'Settings', icon: Settings, order: 100 },
      path: 'settings',
      page,
    }

    const registry = buildRegistry([settings, todos])

    expect(registry.filter((m) => m.id === 'todos')).toEqual([todos])
    expect(registry.at(-1)?.id).toBe('settings')
  })
})
