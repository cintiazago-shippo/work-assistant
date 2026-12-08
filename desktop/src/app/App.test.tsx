import { describe, expect, it } from 'vitest'

import type { FeatureModule } from '@/shared/modules/types'

import { moduleWindow } from './App'

const QuickAdd = () => null
const todos = {
  id: 'todos',
  nav: { label: 'Todos', icon: () => null, order: 2 },
  path: 'todos',
  page: () => null,
  windows: { 'quick-add': QuickAdd },
} as unknown as FeatureModule

describe('module windows', () => {
  it('finds a window by #/window/<module>/<name>', () => {
    expect(moduleWindow([todos], '#/window/todos/quick-add')).toBe(QuickAdd)
  })

  it('is not a window for ordinary routes', () => {
    expect(moduleWindow([todos], '#/todos')).toBeUndefined()
    expect(moduleWindow([todos], '')).toBeUndefined()
  })

  it('is null for unknown windows', () => {
    expect(moduleWindow([todos], '#/window/todos/nope')).toBeNull()
    expect(moduleWindow([todos], '#/window/study/quick-add')).toBeNull()
    expect(moduleWindow([todos], '#/window/todos')).toBeNull()
  })
})
