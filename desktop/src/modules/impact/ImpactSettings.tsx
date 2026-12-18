import { useState } from 'react'

import { usePresenterSettings, useSavePresenterName } from './api'

/** Settings → Impact: the name on the slides (M3.5-D27, S3.5.5). */
export function ImpactSettings() {
  const settings = usePresenterSettings()
  const stored = settings.data?.name ?? ''
  return <NameForm key={stored} stored={stored} suggestion={settings.data?.suggestion ?? null} />
}

function NameForm({ stored, suggestion }: { stored: string; suggestion: string | null }) {
  const save = useSavePresenterName()
  const [name, setName] = useState(stored)
  return (
    <section aria-labelledby="settings-impact">
      <h2 id="settings-impact" className="mb-2 text-sm font-semibold">
        Impact
      </h2>
      <form
        className="space-y-2 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(name)
        }}
      >
        <label className="flex flex-col gap-1.5 text-[13px] font-medium">
          Name on the slides
          <input
            value={name}
            maxLength={80}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => name.trim() !== stored && save.mutate(name)}
            placeholder={suggestion ? `${suggestion} (suggested)` : 'Your name'}
            className="h-[34px] rounded-md border border-zinc-300 px-2.5 text-[13px] font-normal dark:border-zinc-700 dark:bg-zinc-900"
          />
        </label>
        <p className="text-xs text-zinc-500" role="status">
          {save.isError
            ? save.error.message
            : `Shown on every slide with "AI-assisted rating, reviewed by me". Empty uses the suggestion: your Jira name, read from Atlassian, or your GitHub name.`}
        </p>
        {suggestion && !stored && (
          <button
            type="button"
            onClick={() => {
              setName(suggestion)
              save.mutate(suggestion)
            }}
            className="h-[30px] rounded-md border border-zinc-200 px-2.5 text-xs dark:border-zinc-700"
          >
            Use &ldquo;{suggestion}&rdquo;
          </button>
        )}
      </form>
    </section>
  )
}
