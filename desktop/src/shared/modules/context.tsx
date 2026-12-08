import { createContext, type ReactNode, useContext } from 'react'

import type { FeatureModule } from './types'

const ModulesContext = createContext<FeatureModule[]>([])

/** Makes the registered modules available to composition modules such as the dashboard. */
export function ModulesProvider({
  modules,
  children,
}: {
  modules: FeatureModule[]
  children: ReactNode
}) {
  return <ModulesContext.Provider value={modules}>{children}</ModulesContext.Provider>
}

/** Every registered module (the dashboard reads their widgets and quick actions). */
export function useModules(): FeatureModule[] {
  return useContext(ModulesContext)
}
