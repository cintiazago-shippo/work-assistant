import type { WorkAssistantBridge } from '../../electron/shared/bridge'

export type {
  BackendInfo,
  StartupStatus,
  StartupStep,
  WorkAssistantBridge,
} from '../../electron/shared/bridge'
export type { OpenRoute } from '../../electron/shared/bridge'
export {
  APP_NAME,
  OPEN_ROUTES,
  QUICK_ADD_WINDOW,
  WINDOW_ROUTE_PREFIX,
} from '../../electron/shared/bridge'

/** The preload bridge. Throws outside Electron so mistakes are obvious. */
export function bridge(): WorkAssistantBridge {
  const value = window.workAssistant
  if (!value) throw new Error('window.workAssistant is missing: run inside the desktop app')
  return value
}
