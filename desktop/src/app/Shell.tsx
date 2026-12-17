import { PanelRightClose, PanelRightOpen } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'

import { APP_NAME, OPEN_ROUTES } from '@/shared/bridge'
import { isMac } from '@/shared/lib/platform'
import type { FeatureModule } from '@/shared/modules/types'
import { Button } from '@/shared/ui/Button'
import { cn } from '@/shared/ui/cn'
import { PanelSlotContext } from '@/shared/ui/DetailsPanel'
import { Kbd } from '@/shared/ui/Kbd'

import { StatusBar } from './StatusBar'
import { useNavShortcuts } from './useNavShortcuts'

function NavItem({ module }: { module: FeatureModule }) {
  const Icon = module.nav.icon
  return (
    <NavLink
      to={`/${module.path}`}
      className={({ isActive }) =>
        cn(
          'no-drag group flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px]',
          isActive
            ? 'bg-zinc-200/70 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-50'
            : 'text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-900',
        )
      }
    >
      <Icon className="size-4 shrink-0" aria-hidden />
      <span className="flex-1">{module.nav.label}</span>
      {module.nav.shortcut && (
        <span className="opacity-0 transition-opacity group-hover:opacity-100">
          <Kbd keys={module.nav.shortcut} />
        </span>
      )}
    </NavLink>
  )
}

/**
 * Layout from specs/08: sidebar · header + main content · right panel · status bar.
 */
/** Pages the main process opens, e.g. the reminder to close the day (S4.5). */
function useOpenRoute(): void {
  const navigate = useNavigate()
  useEffect(
    () =>
      window.workAssistant?.onOpenRoute?.((route) => {
        if (OPEN_ROUTES.includes(route)) void navigate(route)
      }),
    [navigate],
  )
}

export function Shell({ modules }: { modules: FeatureModule[] }) {
  useNavShortcuts(modules)
  useOpenRoute()
  const [panelOpen, setPanelOpen] = useState(false)
  const [panelEl, setPanelEl] = useState<HTMLElement | null>(null)
  const [claims, setClaims] = useState(0)
  const claim = useCallback(() => {
    setClaims((n) => n + 1)
    setPanelOpen(true)
    return () => setClaims((n) => n - 1)
  }, [])
  const slot = useMemo(
    () => ({ target: panelOpen ? panelEl : null, claim }),
    [panelOpen, panelEl, claim],
  )
  const location = useLocation()
  const current = modules.find((m) => location.pathname.startsWith(`/${m.path}`))
  const top = modules.filter((m) => !m.nav.bottom)
  const bottom = modules.filter((m) => m.nav.bottom)
  const overlays = modules.flatMap((m) =>
    (m.overlays ?? []).map((Overlay, i) => ({ id: `${m.id}-${i}`, Overlay })),
  )

  return (
    <div className="flex h-full flex-col">
      <div className="flex min-h-0 flex-1">
        <aside
          className="drag-region flex w-56 shrink-0 flex-col border-r border-zinc-200 bg-zinc-50 px-2 pb-2 dark:border-zinc-800 dark:bg-zinc-900/40"
          aria-label="Sections"
        >
          {/* Room for the macOS traffic lights. */}
          <div
            className={cn(
              'flex items-center px-2.5 font-semibold',
              isMac() ? 'h-12 pl-20' : 'h-12',
            )}
          >
            {isMac() ? null : APP_NAME}
          </div>
          <nav className="flex flex-1 flex-col gap-0.5">
            {top.map((m) => (
              <NavItem key={m.id} module={m} />
            ))}
          </nav>
          <nav className="flex flex-col gap-0.5">
            {bottom.map((m) => (
              <NavItem key={m.id} module={m} />
            ))}
          </nav>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="drag-region flex h-12 shrink-0 items-center gap-3 border-b border-zinc-200 px-5 dark:border-zinc-800">
            <h1 className="flex-1 text-sm font-semibold">{current?.nav.label ?? APP_NAME}</h1>
            <Button
              variant="ghost"
              className="no-drag px-2"
              aria-label={panelOpen ? 'Close details panel' : 'Open details panel'}
              aria-pressed={panelOpen}
              onClick={() => setPanelOpen((open) => !open)}
            >
              {panelOpen ? (
                <PanelRightClose className="size-4" />
              ) : (
                <PanelRightOpen className="size-4" />
              )}
            </Button>
          </header>
          <main className="min-h-0 flex-1 overflow-y-auto px-5">
            <PanelSlotContext.Provider value={slot}>
              <Outlet />
            </PanelSlotContext.Provider>
          </main>
        </div>

        {panelOpen && (
          <aside
            ref={setPanelEl}
            className="flex w-[22rem] shrink-0 flex-col border-l border-zinc-200 dark:border-zinc-800"
            aria-label="Details panel"
          >
            {claims === 0 && (
              <p className="p-4 text-zinc-500 dark:text-zinc-400">
                Details, live agent logs and approvals appear here.
              </p>
            )}
          </aside>
        )}
      </div>
      <StatusBar />
      {overlays.map(({ id, Overlay }) => (
        <Overlay key={id} />
      ))}
    </div>
  )
}
