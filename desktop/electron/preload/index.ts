/**
 * The only bridge between the sandboxed renderer and the main process (SEC-NFR-03).
 * Exposes a small, typed API; no Node or Electron objects reach the page.
 */
import { contextBridge, ipcRenderer } from 'electron'

import {
  IPC,
  OPEN_ROUTES,
  type OpenRoute,
  type StartupStatus,
  type WorkAssistantBridge,
} from '../shared/bridge'

const bridge: WorkAssistantBridge = {
  getStartupStatus: () => ipcRenderer.invoke(IPC.getStartupStatus) as Promise<StartupStatus>,
  onStartupStatus: (listener) => {
    const handler = (_event: Electron.IpcRendererEvent, status: StartupStatus): void =>
      listener(status)
    ipcRenderer.on(IPC.startupStatus, handler)
    return () => ipcRenderer.removeListener(IPC.startupStatus, handler)
  },
  retryStartup: () => ipcRenderer.invoke(IPC.retryStartup) as Promise<void>,
  openExternal: (url) => ipcRenderer.invoke(IPC.openExternal, url) as Promise<void>,
  reportChange: (module) => ipcRenderer.send(IPC.reportChange, module),
  closeWindow: () => ipcRenderer.send(IPC.closeWindow),
  showQuickAdd: () => ipcRenderer.send(IPC.showQuickAdd),
  chooseFolder: (defaultPath) =>
    ipcRenderer.invoke(IPC.chooseFolder, defaultPath) as Promise<string | null>,
  onWindowShown: (listener) => {
    const handler = (): void => listener()
    ipcRenderer.on(IPC.windowShown, handler)
    return () => ipcRenderer.removeListener(IPC.windowShown, handler)
  },
  onOpenRoute: (listener) => {
    const handler = (_event: Electron.IpcRendererEvent, route: unknown): void => {
      if (OPEN_ROUTES.includes(route as OpenRoute)) listener(route as OpenRoute)
    }
    ipcRenderer.on(IPC.openRoute, handler)
    return () => ipcRenderer.removeListener(IPC.openRoute, handler)
  },
  setPresenting: (on) => ipcRenderer.invoke(IPC.setPresenting, on === true) as Promise<void>,
  saveDeck: (suggestedName, bytes) =>
    ipcRenderer.invoke(IPC.saveDeck, suggestedName, bytes) as Promise<string | null>,
  openSavedFile: (path) => ipcRenderer.invoke(IPC.openSavedFile, path) as Promise<void>,
  showSavedFile: (path) => ipcRenderer.invoke(IPC.showSavedFile, path) as Promise<void>,
  onLeftFullScreen: (listener) => {
    const handler = (): void => listener()
    ipcRenderer.on(IPC.leftFullScreen, handler)
    return () => ipcRenderer.removeListener(IPC.leftFullScreen, handler)
  },
  platform: process.platform as WorkAssistantBridge['platform'],
}

contextBridge.exposeInMainWorld('workAssistant', bridge)
