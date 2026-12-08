import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'
import { createHashRouter, Navigate, RouterProvider } from 'react-router'

import { useLiveUpdates } from '@/shared/events/live'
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

export function App({ modules = registeredModules }: { modules?: FeatureModule[] }) {
  const [queryClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000 } } }),
  )
  const [router] = useState(() => createRouter(modules))

  return (
    <StartupGate>
      <QueryClientProvider client={queryClient}>
        <LiveUpdates />
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StartupGate>
  )
}
