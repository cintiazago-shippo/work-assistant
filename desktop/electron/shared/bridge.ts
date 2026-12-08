/**
 * Contract between the main process, the preload script and the renderer.
 * The renderer only sees `window.workAssistant` (see electron/preload/index.ts).
 */

export const APP_NAME = 'Work Assistant'

export type StartupStep =
  'checking-docker' | 'downloading-database' | 'starting-database' | 'starting-backend' | 'ready'

export type StartupStatus =
  | { state: 'starting'; step: Exclude<StartupStep, 'ready'>; detail?: string }
  | { state: 'ready'; backend: BackendInfo }
  | { state: 'docker-not-installed' }
  | { state: 'docker-not-running' }
  | { state: 'failed'; message: string }

export interface BackendInfo {
  /** e.g. http://127.0.0.1:52713/api/v1 */
  apiBaseUrl: string
  /** Per-launch session token: send as `Authorization: Bearer <token>`. */
  token: string
}

export interface WorkAssistantBridge {
  /** Current startup status (the renderer shows a startup screen until `ready`). */
  getStartupStatus(): Promise<StartupStatus>
  /** Called on every status change. Returns an unsubscribe function. */
  onStartupStatus(listener: (status: StartupStatus) => void): () => void
  /** Run the startup sequence again (after the user started Docker, for example). */
  retryStartup(): Promise<void>
  /** Open an https URL in the default browser. */
  openExternal(url: string): Promise<void>
  platform: 'darwin' | 'win32' | 'linux'
}

export const IPC = {
  getStartupStatus: 'startup:get-status',
  startupStatus: 'startup:status',
  retryStartup: 'startup:retry',
  openExternal: 'shell:open-external',
} as const
