import type { FeatureModule } from '@/shared/modules/types'

import { placeholderModule, plannedSections } from './placeholders'

/**
 * Every feature module, discovered from src/modules/<id>/index.tsx (each exports
 * `featureModule`). Adding a section needs no edit here. Planned sections without a module
 * yet (sections.json) show a placeholder page.
 */
const discovered = import.meta.glob<FeatureModule>('../modules/*/index.tsx', {
  eager: true,
  import: 'featureModule',
})

export function buildRegistry(
  implemented: FeatureModule[],
  planned = plannedSections,
): FeatureModule[] {
  const ids = new Set(implemented.map((m) => m.id))
  const placeholders = planned.filter((s) => !ids.has(s.id)).map(placeholderModule)
  return [...implemented, ...placeholders].sort((a, b) => a.nav.order - b.nav.order)
}

export const modules: FeatureModule[] = buildRegistry(Object.values(discovered))
