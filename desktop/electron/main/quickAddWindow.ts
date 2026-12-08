/**
 * The quick-add window (TOD-FR-04): a small always-on-top window opened by the global
 * shortcut or the menu bar, over whatever app is in front. Enter adds and hides it, Esc or
 * clicking elsewhere hides it. Created once, then shown and hidden.
 */
import { app, BrowserWindow, nativeTheme, screen } from 'electron'

import { IPC } from '../shared/bridge'

export const QUICK_ADD_SIZE = { width: 620, height: 132 }

/** Default `⌘⇧T` (Ctrl+Shift+T elsewhere); `WA_QUICK_ADD_SHORTCUT` overrides it. */
export const QUICK_ADD_SHORTCUT = process.env['WA_QUICK_ADD_SHORTCUT'] ?? 'CommandOrControl+Shift+T'

export class QuickAddWindow {
  private window: BrowserWindow | null = null
  /** Whether our app was in front when the window opened (macOS focus handling). */
  private appWasActive = false

  constructor(
    private readonly options: {
      preload: string
      load: (window: BrowserWindow) => void
      onHidden: () => void
    },
  ) {}

  get webContents(): Electron.WebContents | null {
    return this.window?.webContents ?? null
  }

  isWindow(window: BrowserWindow | null): boolean {
    return window !== null && window === this.window
  }

  toggle(): void {
    if (this.window?.isVisible()) this.hide()
    else this.show()
  }

  show(): void {
    const window = this.window ?? this.create()
    this.appWasActive = BrowserWindow.getFocusedWindow() !== null
    const area = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea
    window.setBounds({
      x: Math.round(area.x + (area.width - QUICK_ADD_SIZE.width) / 2),
      y: Math.round(area.y + area.height * 0.22),
      ...QUICK_ADD_SIZE,
    })
    window.show()
    window.focus()
    window.webContents.send(IPC.windowShown)
  }

  hide(): void {
    const window = this.window
    if (!window?.isVisible()) return
    window.hide()
    // Give the focus back to the app that was in front, not to our main window.
    if (process.platform === 'darwin' && !this.appWasActive) app.hide()
    this.options.onHidden()
  }

  destroy(): void {
    this.window?.destroy()
    this.window = null
  }

  private create(): BrowserWindow {
    const window = new BrowserWindow({
      ...QUICK_ADD_SIZE,
      show: false,
      frame: false,
      resizable: false,
      movable: true,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      skipTaskbar: true,
      alwaysOnTop: true,
      backgroundColor: nativeTheme.shouldUseDarkColors ? '#18181b' : '#ffffff',
      webPreferences: {
        preload: this.options.preload,
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        webSecurity: true,
      },
    })
    window.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true })
    window.on('blur', () => {
      if (!window.webContents.isDevToolsOpened()) this.hide()
    })
    window.on('closed', () => {
      this.window = null
    })
    window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    this.options.load(window)
    this.window = window
    return window
  }
}
