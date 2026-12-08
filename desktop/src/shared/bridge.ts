import type { WorkAssistantBridge } from '../../electron/shared/bridge'

export type {
  BackendInfo,
  StartupStatus,
  StartupStep,
  WorkAssistantBridge,
} from '../../electron/shared/bridge'
export { APP_NAME } from '../../electron/shared/bridge'

/** The preload bridge. Throws outside Electron so mistakes are obvious. */
export function bridge(): WorkAssistantBridge {
  const value = window.workAssistant
  if (!value) throw new Error('window.workAssistant is missing: run inside the desktop app')
  return value
}
