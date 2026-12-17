import { useConnection } from '@/shared/api/connection'
import { useHealth } from '@/shared/api/health'
import { useModules } from '@/shared/modules/context'

import { ClaudeSection } from './ClaudeSection'
import { IntegrationsSection } from './IntegrationsSection'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-6 border-b border-zinc-100 py-2 last:border-0 dark:border-zinc-900">
      <dt className="text-zinc-500 dark:text-zinc-400">{label}</dt>
      <dd className="font-mono text-xs">{value}</dd>
    </div>
  )
}

export function SettingsPage() {
  const backend = useConnection((s) => s.backend)
  const health = useHealth()
  const sections = useModules().flatMap((m) =>
    (m.settingsSections ?? []).map((Section, i) => ({ id: `${m.id}-${i}`, Section })),
  )

  return (
    <div className="mx-auto max-w-2xl space-y-6 py-8">
      <ClaudeSection />
      <IntegrationsSection />
      {sections.map(({ id, Section }) => (
        <Section key={id} />
      ))}
      <section>
        <h2 className="mb-2 text-sm font-semibold">System</h2>
        <dl className="rounded-lg border border-zinc-200 px-4 dark:border-zinc-800">
          <Row label="Backend" value={backend?.apiBaseUrl ?? 'not started'} />
          <Row label="Backend version" value={health.data?.version ?? '—'} />
          <Row label="Database" value={health.data?.database ?? '—'} />
        </dl>
      </section>
    </div>
  )
}
