import type { LucideIcon } from 'lucide-react'
import type { ComponentType } from 'react'

/**
 * What a frontend feature module plugs into the app (specs/01-architecture.md §4).
 * Registered in src/app/modules.ts; one module per backend module.
 *
 * Query keys of a module must start with its `id` (e.g. `['todos', 'list']`): live
 * events refetch `[event.module]` (src/shared/events/live.ts).
 */
export interface FeatureModule {
  /** Same as the backend module name, e.g. "todos". */
  id: string
  nav: {
    label: string
    icon: LucideIcon
    /** Position in the sidebar (lower first). */
    order: number
    /** Digit for ⌘/Ctrl + digit, or "," for settings. */
    shortcut?: string
    /** Pinned to the bottom of the sidebar (settings). */
    bottom?: boolean
  }
  /** Route path without leading slash, e.g. "todos". The page renders inside the shell. */
  path: string
  page: ComponentType
  /**
   * Small windows the main process can open, by name: `windows['quick-add']` is shown at
   * `#/window/<id>/quick-add` (e.g. the global quick-add todo window). Rendered without
   * the shell; close with `bridge().closeWindow()`.
   */
  windows?: Record<string, ComponentType>
  // Added by later slices: widgets (dashboard), commands (command palette), settingsPanel.
}
