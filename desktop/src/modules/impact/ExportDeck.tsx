import { Download, X } from 'lucide-react'
import { useState } from 'react'

import { bridge } from '@/shared/bridge'
import { Button } from '@/shared/ui/Button'

import { fetchDeckFile } from './api'
import type { PeriodRanges } from './periods'

type State =
  | { kind: 'idle' }
  | { kind: 'busy' }
  | { kind: 'saved'; path: string }
  | { kind: 'error'; message: string }

const fileName = (path: string) => path.split(/[\\/]/).pop() ?? path

/**
 * Export .pptx (S3.5.6, IMP-FR-21): the present-mode slides as a PowerPoint file, made by the
 * local backend and saved where I choose (M3.5-D30); then Open or Show in folder.
 */
export function ExportDeck({ period, compare }: { period: PeriodRanges; compare: boolean }) {
  const [state, setState] = useState<State>({ kind: 'idle' })

  const run = async () => {
    setState({ kind: 'busy' })
    try {
      const file = await fetchDeckFile(period, compare)
      const path = await bridge().saveDeck(file.name, file.bytes)
      setState(path ? { kind: 'saved', path } : { kind: 'idle' })
    } catch (error) {
      setState({ kind: 'error', message: error instanceof Error ? error.message : String(error) })
    }
  }
  const act = (action: (path: string) => Promise<void>, path: string) => {
    action(path).catch((error: unknown) =>
      setState({ kind: 'error', message: error instanceof Error ? error.message : String(error) }),
    )
  }

  return (
    <div className="relative">
      <Button onClick={() => void run()} disabled={state.kind === 'busy'}>
        <Download className="size-3.5" aria-hidden />
        {state.kind === 'busy' ? 'Exporting…' : 'Export .pptx'}
      </Button>
      {(state.kind === 'saved' || state.kind === 'error') && (
        <div
          role={state.kind === 'error' ? 'alert' : 'status'}
          aria-label="Export"
          className="absolute top-full right-0 z-20 mt-2 flex w-max max-w-[36rem] items-center gap-2 rounded-md border border-zinc-200 bg-white px-3 py-2 text-[13px] shadow-md dark:border-zinc-700 dark:bg-zinc-900"
        >
          {state.kind === 'saved' ? (
            <>
              <span className="min-w-0 truncate">
                Saved <strong className="font-medium">{fileName(state.path)}</strong>
              </span>
              <Button
                variant="ghost"
                className="h-7 shrink-0 px-2 whitespace-nowrap"
                onClick={() => act(bridge().openSavedFile, state.path)}
              >
                Open
              </Button>
              <Button
                variant="ghost"
                className="h-7 shrink-0 px-2 whitespace-nowrap"
                onClick={() => act(bridge().showSavedFile, state.path)}
              >
                Show in folder
              </Button>
            </>
          ) : (
            <span className="text-red-700 dark:text-red-400">Couldn't export: {state.message}</span>
          )}
          <button
            type="button"
            aria-label="Dismiss"
            onClick={() => setState({ kind: 'idle' })}
            className="rounded p-0.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="size-3.5" aria-hidden />
          </button>
        </div>
      )}
    </div>
  )
}
