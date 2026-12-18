import { join } from 'node:path'

import {
  app,
  BrowserWindow,
  dialog,
  globalShortcut,
  ipcMain,
  Menu,
  nativeImage,
  net,
  Notification,
  powerMonitor,
  protocol,
  safeStorage,
  shell,
  Tray,
} from 'electron'

import {
  APP_NAME,
  IPC,
  type OpenRoute,
  QUICK_ADD_WINDOW,
  REVIEW_ROUTE,
  WINDOW_ROUTE_PREFIX,
} from '../shared/bridge'
import { BackendProcess, backendCommand, freePort, RestartBudget, waitForHealth } from './backend'
import { extendedPath } from './config'
import { databasePassword, newSessionToken } from './credentials'
import { DeckFiles } from './deckFiles'
import { menuBarText, summaryFetcher, TodosLeftCounter } from './menuBar'
import { createRun } from './process'
import { QUICK_ADD_SHORTCUT, QuickAddWindow } from './quickAddWindow'
import { CloseDayReminder, type Notify, reminderBackend } from './reminder'
import { Startup } from './startup'

/** URLs the app asked to open, recorded instead of opened in e2e runs. */
const e2eOpenedUrls: string[] = []
const APP_SCHEME = 'app'
const APP_ORIGIN = `${APP_SCHEME}://work-assistant`
const DEV_SERVER_URL = process.env['ELECTRON_RENDERER_URL']

app.setName(APP_NAME)
protocol.registerSchemesAsPrivileged([
  { scheme: APP_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } },
])

if (!app.requestSingleInstanceLock()) app.quit()

const env = { ...process.env, PATH: extendedPath() }
const backend = new BackendProcess()
const budget = new RestartBudget()
const startup = new Startup({
  run: createRun(env),
  backend,
  backendCommand: () =>
    backendCommand({
      isPackaged: app.isPackaged,
      appPath: app.getAppPath(),
      resourcesPath: process.resourcesPath,
      backendDir: process.env['WA_BACKEND_DIR'],
    }),
  freePort,
  sessionToken: newSessionToken,
  databasePassword: () =>
    databasePassword(join(app.getPath('userData'), 'db-credentials.bin'), safeStorage),
  waitForHealth,
  restartAllowed: () => budget.tryConsume(),
  databaseUrlOverride: process.env['WA_DATABASE_URL'],
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  allowedOrigins: DEV_SERVER_URL ? [new URL(DEV_SERVER_URL).origin] : [APP_ORIGIN],
  baseEnv: { ...env, WA_LOG_JSON: 'true' },
  log: (message) => console.log(`[startup] ${message}`),
})

let mainWindow: BrowserWindow | null = null
let tray: Tray | null = null
let shortcutRegistered = false
const PRELOAD = join(import.meta.dirname, '../preload/index.cjs')

/** Loads the renderer; `hash` selects a module window, e.g. `#/window/todos/quick-add`. */
function loadRenderer(window: BrowserWindow, hash = ''): void {
  if (DEV_SERVER_URL) void window.loadURL(`${DEV_SERVER_URL}${hash}`)
  else void window.loadURL(`${APP_ORIGIN}/index.html${hash}`)
}

const counter = new TodosLeftCounter((left) => updateTray(left))
const quickAdd = new QuickAddWindow({
  preload: PRELOAD,
  load: (window) => loadRenderer(window, `${WINDOW_ROUTE_PREFIX}${QUICK_ADD_WINDOW}`),
  onHidden: () => counter.refresh(),
})

/** Notifications the e2e test sees instead of real ones (no notification server in CI). */
const e2eNotifications: { title: string; body: string; click: () => void }[] = []
let shownNotification: Notification | null = null // kept so it isn't collected before a click

const notify: Notify = (title, body, onClick) => {
  if (process.env['WA_E2E'] === '1') {
    e2eNotifications.push({ title, body, click: onClick })
    return
  }
  if (!Notification.isSupported()) return
  shownNotification = new Notification({ title, body })
  shownNotification.on('click', onClick)
  shownNotification.show()
}

/** Show the window on a page: a new window loads it, an open one is asked to go there. */
function openRoute(route: OpenRoute): void {
  if (!mainWindow) {
    createWindow(`#${route}`)
    return
  }
  showMainWindow()
  mainWindow.webContents.send(IPC.openRoute, route)
}

const reminder = new CloseDayReminder(notify, () => openRoute(REVIEW_ROUTE))

function showMainWindow(): void {
  if (!mainWindow) createWindow()
  if (mainWindow?.isMinimized()) mainWindow.restore()
  mainWindow?.show()
  mainWindow?.focus()
}

function trayIcon(): Electron.NativeImage {
  const dir = app.isPackaged
    ? join(process.resourcesPath, 'tray')
    : join(app.getAppPath(), 'resources', 'tray')
  const image = nativeImage.createFromPath(join(dir, 'trayTemplate.png'))
  image.setTemplateImage(true) // macOS recolors it for light and dark menu bars
  return image
}

function updateTray(left: number | null): void {
  if (!tray) return
  const text = menuBarText(left)
  if (process.platform === 'darwin') tray.setTitle(text.title)
  tray.setToolTip(text.tooltip)
  tray.setContextMenu(
    Menu.buildFromTemplate([
      {
        label: 'Quick Add Todo…',
        accelerator: shortcutRegistered ? QUICK_ADD_SHORTCUT : undefined,
        click: () => quickAdd.show(),
      },
      { label: `Open ${APP_NAME}`, click: showMainWindow },
      { type: 'separator' },
      { label: text.tooltip.replace(`${APP_NAME}: `, ''), enabled: false, visible: left !== null },
      { type: 'separator', visible: left !== null },
      { label: `Quit ${APP_NAME}`, role: 'quit' },
    ]),
  )
}

function createTray(): void {
  tray = new Tray(trayIcon())
  updateTray(counter.value)
}

function registerQuickAddShortcut(): void {
  shortcutRegistered = globalShortcut.register(QUICK_ADD_SHORTCUT, () => quickAdd.toggle())
  if (!shortcutRegistered) {
    console.warn(`[quick-add] ${QUICK_ADD_SHORTCUT} is taken by another app; use the menu bar`)
  }
}

function createWindow(hash = ''): void {
  mainWindow = new BrowserWindow({
    title: APP_NAME,
    width: 1360,
    height: 860,
    minWidth: 960,
    minHeight: 600,
    show: false,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    webPreferences: {
      preload: PRELOAD,
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
    },
  })
  mainWindow.once('ready-to-show', () => mainWindow?.show())
  mainWindow.on('leave-full-screen', () => {
    mainWindow?.webContents.send(IPC.leftFullScreen) // ends present mode if it was on
  })
  mainWindow.on('closed', () => {
    mainWindow = null
    // The hidden quick-add window would keep the app alive: quit as before (not macOS).
    if (process.platform !== 'darwin') app.quit()
  })

  // Links open in the default browser; the window never navigates away (SEC-NFR-03).
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
  mainWindow.webContents.on('will-navigate', (event, url) => {
    const allowed = DEV_SERVER_URL ? url.startsWith(DEV_SERVER_URL) : url.startsWith(APP_ORIGIN)
    if (!allowed) event.preventDefault()
  })

  loadRenderer(mainWindow, hash)
}

function registerIpc(): void {
  const fromOurWindow = (event: Electron.IpcMainInvokeEvent | Electron.IpcMainEvent): boolean =>
    (mainWindow !== null && event.sender === mainWindow.webContents) ||
    event.sender === quickAdd.webContents

  ipcMain.handle(IPC.getStartupStatus, (event) => {
    if (!fromOurWindow(event)) throw new Error('unauthorized sender')
    return startup.status
  })
  ipcMain.handle(IPC.retryStartup, (event) => {
    if (!fromOurWindow(event)) throw new Error('unauthorized sender')
    return startup.start()
  })
  ipcMain.handle(IPC.openExternal, (event, url: unknown) => {
    if (!fromOurWindow(event)) throw new Error('unauthorized sender')
    if (typeof url !== 'string') throw new Error('only https links')
    if (process.env['WA_E2E'] === '1' && url.startsWith('http://127.0.0.1:')) {
      e2eOpenedUrls.push(url) // the e2e test plays the browser (fake local OAuth server)
      return
    }
    if (!url.startsWith('https://')) throw new Error('only https links')
    return shell.openExternal(url)
  })
  ipcMain.on(IPC.reportChange, (event, module: unknown) => {
    if (!fromOurWindow(event)) return
    if (module === 'todos') counter.refresh()
    if (module === 'performance') reminder.refresh() // day closed, reminder changed
  })
  ipcMain.handle(IPC.chooseFolder, async (event, defaultPath: unknown) => {
    if (!fromOurWindow(event) || !mainWindow) return null
    const result = await dialog.showOpenDialog(mainWindow, {
      properties: ['openDirectory'],
      defaultPath:
        typeof defaultPath === 'string' && defaultPath
          ? defaultPath
          : join(app.getPath('home'), 'dev', 'projects'),
    })
    return result.canceled ? null : (result.filePaths[0] ?? null)
  })
  // Present mode (S3.5.5): only the main window, and it gets back the state it had
  let wasFullScreen: boolean | null = null
  ipcMain.handle(IPC.setPresenting, (event, on: unknown) => {
    if (!mainWindow || event.sender !== mainWindow.webContents)
      throw new Error('unauthorized sender')
    if (on === true && wasFullScreen === null) {
      wasFullScreen = mainWindow.isFullScreen()
      mainWindow.setFullScreen(true)
    } else if (on !== true && wasFullScreen !== null) {
      if (!wasFullScreen) mainWindow.setFullScreen(false)
      wasFullScreen = null
    }
  })
  // Export (S3.5.6): the Save dialog writes the deck; Open / Show only what it saved
  const decks = new DeckFiles({
    stateFile: join(app.getPath('userData'), 'deck-export.json'),
    downloads: app.getPath('downloads'),
    ask: async (defaultPath) => {
      if (!mainWindow) return null
      const result = await dialog.showSaveDialog(mainWindow, {
        defaultPath,
        filters: [{ name: 'PowerPoint', extensions: ['pptx'] }],
      })
      return result.canceled || !result.filePath ? null : result.filePath
    },
    fixedFolder:
      process.env['WA_E2E'] === '1' ? process.env['WA_E2E_SAVE_DIR'] || undefined : undefined,
  })
  const fromMainWindow = (event: Electron.IpcMainInvokeEvent): boolean =>
    mainWindow !== null && event.sender === mainWindow.webContents
  ipcMain.handle(IPC.saveDeck, (event, name: unknown, bytes: unknown) => {
    if (!fromMainWindow(event)) throw new Error('unauthorized sender')
    return decks.save(name, bytes)
  })
  ipcMain.handle(IPC.openSavedFile, async (event, path: unknown) => {
    if (!fromMainWindow(event) || !decks.isSaved(path)) throw new Error('not a saved deck')
    if (process.env['WA_E2E'] === '1') return // no PowerPoint in e2e runs
    const error = await shell.openPath(path)
    if (error) throw new Error(error)
  })
  ipcMain.handle(IPC.showSavedFile, (event, path: unknown) => {
    if (!fromMainWindow(event) || !decks.isSaved(path)) throw new Error('not a saved deck')
    if (process.env['WA_E2E'] !== '1') shell.showItemInFolder(path)
  })
  ipcMain.on(IPC.showQuickAdd, (event) => {
    if (fromOurWindow(event)) quickAdd.show()
  })
  ipcMain.on(IPC.closeWindow, (event) => {
    if (event.sender === quickAdd.webContents) quickAdd.hide()
  })
  startup.onStatus((status) => {
    for (const contents of [mainWindow?.webContents, quickAdd.webContents]) {
      contents?.send(IPC.startupStatus, status)
    }
    counter.connect(
      status.state === 'ready'
        ? summaryFetcher(status.backend, (url, init) => net.fetch(url, init))
        : null,
    )
    reminder.connect(
      status.state === 'ready'
        ? reminderBackend(status.backend, (url, init) => net.fetch(url, init))
        : null,
    )
  })
}

function serveRenderer(): void {
  const root = join(import.meta.dirname, '../renderer')
  protocol.handle(APP_SCHEME, (request) => {
    const { pathname } = new URL(request.url)
    const file = join(root, decodeURIComponent(pathname))
    if (!file.startsWith(root)) return new Response('forbidden', { status: 403 })
    return net.fetch(`file://${file}`)
  })
}

app.on('second-instance', showMainWindow)

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('activate', () => {
  if (!mainWindow) createWindow()
})

app.on('will-quit', () => {
  globalShortcut.unregisterAll()
  counter.stop()
  reminder.stop()
})

let quitting = false
app.on('before-quit', (event) => {
  if (quitting) return
  quitting = true
  event.preventDefault()
  void startup.stop().finally(() => app.quit())
})

void app.whenReady().then(() => {
  serveRenderer()
  registerIpc()
  createWindow()
  createTray()
  registerQuickAddShortcut()
  void startup.start()
  powerMonitor.on('resume', () => reminder.refresh()) // a missed reminder shows now (M4-D14)
  // The end-to-end test cannot press a global shortcut: it opens the window this way.
  if (process.env['WA_E2E'] === '1') {
    Object.assign(globalThis, {
      workAssistantE2E: {
        showQuickAdd: () => quickAdd.show(),
        todosLeft: () => counter.value,
        openedUrls: () => [...e2eOpenedUrls],
        notifications: () => e2eNotifications.map(({ title, body }) => ({ title, body })),
        clickNotification: (index: number) => e2eNotifications[index]?.click(),
        checkReminder: () => reminder.check(),
      },
    })
  }
})
