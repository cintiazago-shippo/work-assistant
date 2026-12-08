import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { type ComponentType, useState } from 'react'
import { createHashRouter, Navigate, RouterProvider } from 'react-router'

import { WINDOW_ROUTE_PREFIX } from '@/shared/bridge'
import { useLiveUpdates } from '@/shared/events/live'
import { ModulesProvider } from '@/shared/modules/context'
import type { FeatureModule } from '@/shared/modules/types'

import { modules as registeredModules } from './modules'
import { Shell } from './Shell'
import { StartupGate } from './StartupGate'

export function createRouter(modules: FeatureModule[]) {
  // Hash routing: works the same from the dev server and the app:// protocol.
  return createHashRouter([
    {
      path: '/',
      element: <Shell modules={modules} />,
      children: [
        { index: true, element: <Navigate to="/dashboard" replace /> },
        ...modules.map((m) => ({ path: `${m.path}/*`, Component: m.page })),
        { path: '*', element: <Navigate to="/dashboard" replace /> },
      ],
    },
  ])
}

function LiveUpdates() {
  useLiveUpdates()
  return null
}

/** `#/window/todos/quick-add` → the `quick-add` window of the `todos` module. */
export function moduleWindow(
  modules: FeatureModule[],
  hash: string,
): ComponentType | null | undefined {
  if (!hash.startsWith(WINDOW_ROUTE_PREFIX)) return undefined // not a module window
  const [moduleId, name] = hash.slice(WINDOW_ROUTE_PREFIX.length).split('/')
  const module = modules.find((m) => m.id === moduleId)
  return (name ? module?.windows?.[name] : undefined) ?? null
}

export function App({ modules = registeredModules }: { modules?: FeatureModule[] }) {
  const [queryClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000 } } }),
  )
  const [Window] = useState(() => moduleWindow(modules, window.location.hash))
  const [router] = useState(() => (Window === undefined ? createRouter(modules) : null))

  return (
    <StartupGate compact={Window !== undefined}>
      <QueryClientProvider client={queryClient}>
        <ModulesProvider modules={modules}>
          {Window === undefined && router ? (
            <>
              <LiveUpdates />
              <RouterProvider router={router} />
            </>
          ) : Window ? (
            <Window />
          ) : (
            <p className="p-4 text-red-600">Unknown window {window.location.hash}</p>
          )}
        </ModulesProvider>
      </QueryClientProvider>
    </StartupGate>
  )
}
