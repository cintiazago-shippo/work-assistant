import { useEffect } from 'react'

import { isMac } from '@/shared/lib/platform'
import { Button } from '@/shared/ui/Button'

import { useUndo } from '@/shared/lib/undo'

/** "Deleted 'x' · Undo" for 5 s; ⌘Z / Ctrl+Z undoes too. */
export function UndoToast() {
  const entry = useUndo((s) => s.entry)
  const dismiss = useUndo((s) => s.dismiss)

  useEffect(() => {
    if (!entry) return
    const onKey = (event: KeyboardEvent) => {
      const mod = isMac() ? event.metaKey : event.ctrlKey
      const editing = event.target instanceof HTMLInputElement
      if (mod && event.key.toLowerCase() === 'z' && !editing) {
        event.preventDefault()
        entry.undo()
        dismiss(entry.id)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [entry, dismiss])

  if (!entry) return null
  return (
    <div
      role="status"
      className="fixed bottom-10 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-lg bg-zinc-900 py-1.5 pr-1.5 pl-4 text-[13px] text-white shadow-lg dark:bg-zinc-100 dark:text-zinc-900"
    >
      <span>{entry.message}</span>
      <Button
        variant="ghost"
        className="text-indigo-300 hover:bg-white/10 dark:text-indigo-700 dark:hover:bg-black/10"
        onClick={() => {
          entry.undo()
          dismiss(entry.id)
        }}
      >
        Undo
      </Button>
    </div>
  )
}
