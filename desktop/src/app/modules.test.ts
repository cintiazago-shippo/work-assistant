import { Settings, Star } from 'lucide-react'
import { describe, expect, it } from 'vitest'

import type { FeatureModule } from '@/shared/modules/types'

import { buildRegistry, modules } from './modules'

const page = () => null

describe('module registry', () => {
  it('discovers implemented modules and fills the rest with planned placeholders', () => {
    const ids = modules.map((m) => m.id)
    // Every planned section is present, in spec order; new modules may sit in between.
    const planned = ['dashboard', 'todos', 'tasks', 'incidents', 'reviews', 'study', 'performance']
    expect(ids.filter((id) => planned.includes(id))).toEqual(planned)
    expect(ids.at(-1)).toBe('settings')
    expect(new Set(ids).size).toBe(ids.length)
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
