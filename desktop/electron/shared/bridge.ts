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
  /**
   * Tell the main process that data of `module` changed (a live event arrived), so the
   * menu bar counters refresh. Fire and forget.
   */
  reportChange(module: string): void
  /** Ask me for a folder (e.g. a repository); `null` if I cancel. */
  chooseFolder(defaultPath?: string): Promise<string | null>
  /** Open the global quick-add todo window (same as the ⌘⇧T shortcut). */
  showQuickAdd(): void
  /** Hide the window this page runs in (quick-add window). */
  closeWindow(): void
  /** Called each time this window is shown again (e.g. by the quick-add shortcut). */
  onWindowShown(listener: () => void): () => void
  /** The main process asks to open a page (a notification was clicked); one of OPEN_ROUTES. */
  onOpenRoute(listener: (route: OpenRoute) => void): () => void
  /**
   * Present mode (S3.5.5): `true` makes the main window full screen, `false` puts it back as it
   * was. Only the main window may ask.
   */
  setPresenting(on: boolean): Promise<void>
  /** Called when the window leaves full screen on its own (the OS's button), to end presenting. */
  onLeftFullScreen(listener: () => void): () => void
  /**
   * Export (S3.5.6): asks where to save the deck (the folder I used last, else Downloads) and
   * writes it. The saved path, or `null` if I cancel. Only the main window may ask.
   */
  saveDeck(suggestedName: string, bytes: Uint8Array): Promise<string | null>
  /** Opens a deck saved by `saveDeck` this session in its app (PowerPoint, Keynote…). */
  openSavedFile(path: string): Promise<void>
  /** Shows a deck saved by `saveDeck` this session in Finder / Explorer. */
  showSavedFile(path: string): Promise<void>
  platform: 'darwin' | 'win32' | 'linux'
}

/** Small windows modules open, addressed as `<module>/<name>` (e.g. `todos/quick-add`). */
export const WINDOW_ROUTE_PREFIX = '#/window/'
export const QUICK_ADD_WINDOW = 'todos/quick-add'

/** Pages the main process may open in the window (SEC-NFR-03: nothing else is accepted). */
export const OPEN_ROUTES = ['/performance/review'] as const
export type OpenRoute = (typeof OPEN_ROUTES)[number]
/** Today's Daily review: what the reminder to close the day opens (S4.5). */
export const REVIEW_ROUTE: OpenRoute = '/performance/review'

export const IPC = {
  getStartupStatus: 'startup:get-status',
  startupStatus: 'startup:status',
  retryStartup: 'startup:retry',
  openExternal: 'shell:open-external',
  reportChange: 'events:changed',
  closeWindow: 'window:close',
  showQuickAdd: 'window:show-quick-add',
  chooseFolder: 'dialog:choose-folder',
  windowShown: 'window:shown',
  openRoute: 'window:open-route',
  setPresenting: 'window:set-presenting',
  leftFullScreen: 'window:left-full-screen',
  saveDeck: 'file:save-deck',
  openSavedFile: 'file:open',
  showSavedFile: 'file:show',
} as const
