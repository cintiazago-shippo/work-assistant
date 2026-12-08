import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'

import { Shell } from '@/app/Shell'
import { ModulesProvider } from '@/shared/modules/context'
import type { FeatureModule } from '@/shared/modules/types'

/** Renders the shell with the given modules at `path`, with a fresh query client. */
export function renderShell(modules: FeatureModule[], path = '/dashboard') {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(
    [
      {
        path: '/',
        element: <Shell modules={modules} />,
        children: modules.map((m) => ({ path: `${m.path}/*`, Component: m.page })),
      },
    ],
    { initialEntries: [path] },
  )
  return {
    router,
    ...render(
      <QueryClientProvider client={queryClient}>
        <ModulesProvider modules={modules}>
          <RouterProvider router={router} />
        </ModulesProvider>
      </QueryClientProvider>,
    ),
  }
}

/** Fake backend responses for `fetch`, keyed by path suffix. */
export function fakeBackend(routes: Record<string, () => Response>): typeof fetch {
  return (async (input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : String(input)
    const key = Object.keys(routes).find((suffix) => url.endsWith(suffix))
    const handler = key === undefined ? undefined : routes[key]
    return handler ? handler() : new Response('not found', { status: 404 })
  }) as typeof fetch
}
