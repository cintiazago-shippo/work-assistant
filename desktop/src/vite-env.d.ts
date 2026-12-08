/// <reference types="vite/client" />
import type { WorkAssistantBridge } from '../electron/shared/bridge'

declare global {
  interface Window {
    /** Set by electron/preload/index.ts. */
    workAssistant?: WorkAssistantBridge
  }
}
