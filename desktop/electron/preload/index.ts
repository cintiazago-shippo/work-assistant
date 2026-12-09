/**
 * The only bridge between the sandboxed renderer and the main process (SEC-NFR-03).
 * Exposes a small, typed API; no Node or Electron objects reach the page.
 */
import { contextBridge, ipcRenderer } from 'electron'

import { IPC, type StartupStatus, type WorkAssistantBridge } from '../shared/bridge'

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
  platform: process.platform as WorkAssistantBridge['platform'],
}

contextBridge.exposeInMainWorld('workAssistant', bridge)
