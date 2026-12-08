import { join } from 'node:path'

import { app, BrowserWindow, ipcMain, net, protocol, safeStorage, shell } from 'electron'

import { APP_NAME, IPC } from '../shared/bridge'
import { BackendProcess, backendCommand, freePort, RestartBudget, waitForHealth } from './backend'
import { extendedPath } from './config'
import { databasePassword, newSessionToken } from './credentials'
import { createRun } from './process'
import { Startup } from './startup'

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

function createWindow(): void {
  mainWindow = new BrowserWindow({
    title: APP_NAME,
    width: 1360,
    height: 860,
    minWidth: 960,
    minHeight: 600,
    show: false,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    webPreferences: {
      preload: join(import.meta.dirname, '../preload/index.cjs'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
    },
  })
  mainWindow.once('ready-to-show', () => mainWindow?.show())

  // Links open in the default browser; the window never navigates away (SEC-NFR-03).
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
  mainWindow.webContents.on('will-navigate', (event, url) => {
    const allowed = DEV_SERVER_URL ? url.startsWith(DEV_SERVER_URL) : url.startsWith(APP_ORIGIN)
    if (!allowed) event.preventDefault()
  })

  if (DEV_SERVER_URL) void mainWindow.loadURL(DEV_SERVER_URL)
  else void mainWindow.loadURL(`${APP_ORIGIN}/index.html`)
}

function registerIpc(): void {
  const fromOurWindow = (event: Electron.IpcMainInvokeEvent): boolean =>
    mainWindow !== null && event.sender === mainWindow.webContents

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
    if (typeof url !== 'string' || !url.startsWith('https://')) throw new Error('only https links')
    return shell.openExternal(url)
  })
  startup.onStatus((status) => mainWindow?.webContents.send(IPC.startupStatus, status))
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

app.on('second-instance', () => {
  if (mainWindow?.isMinimized()) mainWindow.restore()
  mainWindow?.focus()
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow()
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
  void startup.start()
})
