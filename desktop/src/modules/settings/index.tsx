import { Settings } from 'lucide-react'

import { useConnection } from '@/shared/api/connection'
import { useHealth } from '@/shared/api/health'
import type { FeatureModule } from '@/shared/modules/types'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-6 border-b border-zinc-100 py-2 last:border-0 dark:border-zinc-900">
      <dt className="text-zinc-500 dark:text-zinc-400">{label}</dt>
      <dd className="font-mono text-xs">{value}</dd>
    </div>
  )
}

function SettingsPage() {
  const backend = useConnection((s) => s.backend)
  const health = useHealth()

  return (
    <div className="mx-auto max-w-2xl space-y-6 py-8">
      <section>
        <h2 className="mb-2 text-sm font-semibold">System</h2>
        <dl className="rounded-lg border border-zinc-200 px-4 dark:border-zinc-800">
          <Row label="Backend" value={backend?.apiBaseUrl ?? 'not started'} />
          <Row label="Backend version" value={health.data?.version ?? '—'} />
          <Row label="Database" value={health.data?.database ?? '—'} />
        </dl>
      </section>
      <p className="text-zinc-500 dark:text-zinc-400">
        Integrations (MCP servers), the company Anthropic key and module settings arrive in M2.
      </p>
    </div>
  )
}

export const settingsModule: FeatureModule = {
  id: 'settings',
  nav: { label: 'Settings', icon: Settings, order: 100, shortcut: ',', bottom: true },
  path: 'settings',
  page: SettingsPage,
}
