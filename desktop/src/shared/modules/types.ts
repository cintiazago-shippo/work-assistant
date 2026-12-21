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
  /** Dashboard widgets (DSH-FR-01): appear on the dashboard without changing it. */
  widgets?: WidgetDefinition[]
  /** Small items in the status bar (e.g. "1 approval waiting"); always mounted. */
  statusItems?: ComponentType[]
  /** Buttons in the dashboard's quick actions bar (DSH-FR-03). */
  quickActions?: QuickAction[]
  /**
   * Always mounted inside the shell (with the router), whatever page is open: dialogs a
   * quick action or a shortcut opens from anywhere (e.g. the New task dialog, S3.3).
   */
  overlays?: ComponentType[]
  /**
   * Items for the dashboard's "Waiting for you" list (DSH-FR-02), next to the agent
   * approvals: each component renders its own `<li>`s, or nothing (e.g. plans to approve).
   */
  waitingItems?: ComponentType[]
  /** Sections on the Settings page, under the module's own heading (e.g. Performance, S4.5). */
  settingsSections?: ComponentType[]
  // Added by later slices: commands (command palette).
}

/** A dashboard tile. Its data comes from the module's own API (M1-D2). */
export interface WidgetDefinition {
  /** Unique across modules, e.g. "todos.today". */
  id: string
  title: string
  /** Position on the dashboard (lower first). */
  order: number
  /** Columns it spans on a wide screen (1-3). */
  span?: 1 | 2 | 3
  /** Where "View all" goes, e.g. "/todos". */
  link?: string
  component: ComponentType
}

/** A dashboard quick action: navigate to `to`, or `run` something. */
export interface QuickAction {
  id: string
  label: string
  icon: LucideIcon
  /** Shown next to the label, e.g. "⌘⇧T". */
  shortcut?: string
  order: number
  to?: string
  run?: () => void
  /** Renders its own button instead (it can read data, e.g. to disable itself; S5.2). */
  component?: ComponentType
}
